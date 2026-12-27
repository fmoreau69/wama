"""
TranslatorService (ROADMAP §10.B) — exécute une décision de routing langue ([[lang_routing]]).

Traduit du texte — par défaut le modèle que le tirage COMMUN retient pour la tâche `translation` et
le compte (`llm_utils.drawn_llm(user, task=…)`, 2026-12-20) — ou pour le SYSTÈME, aucun compte
(2026-12-24) —, translategemma local pour un visiteur non connecté et en repli (`LOCAL_MODEL`) — avec :
- **passthrough** si langue source == cible (zéro appel) ;
- **cache** (Django cache) pour ne pas retraduire ;
- **glossaire do-not-translate** (termes métier Lescot) injecté en consigne ;
- **découpage** par paragraphes (translategemma : fenêtre de traduction effective ~2K tokens).

PAS de MT en chaîne : le routing ne déclenche une traduction QUE quand le modèle cible ne gère
pas la langue (cf. [[lang_routing]]). Le service est l'ACTEUR ; lang_routing est le DÉCIDEUR.

NB : vit en `common/utils` pour l'instant (réutilisé par plusieurs apps) ; graduera en app
`wama/translator/` quand il faudra modèles/vues/tool_api/glossaire éditable.

LE MODÈLE EST UNE CLÉ DE CATALOGUE (2026-10-16, l'app Translator — décision de Fabien : réutiliser
la brique plutôt qu'un serveur externe). Elle était figée sur `translategemma:12b` : une app dont
le réglage « Modèle » vient du catalogue (route F4b) doit pouvoir en désigner un autre, local ou
distant. Une clé `ollama:*` garde la voie locale d'origine (résidence pilotée par le gouverneur) ;
toute autre passe par `llm_utils.chat_with_catalog_model`, avec la clé et la garde cloud de
`user`. `auto` se TIRE avant (`auto_model.resolve_model_choice`) : il n'est pas une clé.
`on_chunk(texte traduit jusqu'ici)` : appelé après chaque morceau — l'aperçu « pendant »
(`preview_utils.publish_partial_text`) d'un long texte qui se traduit.
"""
from __future__ import annotations

import hashlib
import logging
import re

# La paire d'une traduction, telle que la note de traduction la range (2026-12-25).
from wama.common.catalog.measures import translation_group

logger = logging.getLogger(__name__)

#: Une balise de mise en forme de `document_text` (`<t1>`, `</t1>`) — la même forme, sans
#: importer la brique (ce module s'importe sans les librairies de documents).
_MARKUP = re.compile(r'</?t\d+>', re.IGNORECASE)

_CHUNK_CHARS = 4000  # ~ sous la fenêtre de traduction effective de translategemma (~2K tokens)


#: La TÂCHE par laquelle le traducteur se tire (`ModelTask.TRANSLATION`, nommée ici en clair : ce
#: module s'importe sans Django).
TRANSLATION_TASK = 'translation'
#: Le traducteur LOCAL — le REPLI du tirage : visiteur non connecté (la clé de l'instance ne part
#: jamais pour lui), catalogue muet, modèle tiré qui ne répond pas. ⚠ Jusqu'au 2026-12-24 « sans
#: compte » (`user=None`) le rendait aussi ; c'est désormais le tirage du SYSTÈME, qui emprunte les
#: clés d'instance partagées (décision de Fabien : « ILaaS pour une utilisation par le système »,
#: `cloud_models.allowed_cloud_keys(None)`). C'est lui que sert le service de traduction
#: (`wama/common/translation/service.py`).
#: Le défaut d'un compte connu était FIGÉ du 2026-12-19 au 2026-12-20 (`DEFAULT_MODEL`,
#: `ilaas:gemma-4-31b`, sur une mesure de 22 requêtes, `WAMA_LLM.md §2bis`) ; il est TIRÉ depuis que
#: la traduction est notée (chrF sur FLORES+, `WAMA_QUALITE §10.13`) — décision de Fabien.
LOCAL_MODEL = 'ollama:translategemma:12b'
#: Repère « pas de réglage » : la température stable de `llm_utils` (lue à l'appel, ce module
#: s'importe sans Django).
_STEADY = object()
#: Version de la consigne de `_translate_chunk`, inscrite dans la clé de cache : la changer à
#: chaque réécriture de la consigne. 2 = langues nommées par code ISO 639-1, source détectée.
PROMPT_VERSION = 2
#: Jetons laissés à un traducteur DISTANT en plus d'un jeton par caractère du texte — une borne qu'aucune
#: traduction n'atteint, pour qu'un modèle en boucle s'arrête (`answer_bound`) ; plus large pour un modèle
#: qui raisonne, il le prend sur le même budget.
REMOTE_MARGIN_TOKENS = 3000
REMOTE_REASONING_MARGIN_TOKENS = 16000
#: Jetons laissés à un traducteur LOCAL (Ollama) en plus d'un jeton par caractère de la consigne. C'était
#: 1 500 en tout, et une réponse coupée là passait pour une traduction : un morceau plein (4 000 caractères) vers
#: l'arabe en prend 1 293 (mesuré le 2026-12-27). La borne d'un morceau plein, 7 400 jetons, tient dans le
#: délai de 120 s quand la carte est libre (81 jetons/s, 10 s de chargement, mesurés le même jour) : une boucle
#: y finit à la borne, donc au compte du modèle, avant le délai, qui la ferait relancer comme une panne.
LOCAL_ANSWER_TOKENS = 3000
#: Une RÉPONSE qui refuse au lieu de traduire (2026-12-22, relevé à la revérification : un modèle
#: qui répondait « je ne peux pas… » passait pour une traduction réussie). Deux marques ENSEMBLE :
#: une ouverture d'excuse ou d'empêchement (`_REFUSAL_OPENING`) ET la tâche ou le modèle nommés
#: (`_REFUSAL_SUBJECT` : traduire, ce texte, « en tant qu'IA »…). L'ouverture seule ne suffit pas —
#: elle se TRADUIT (relecteur neuf du 2026-12-23 : « Sorry for the delay » → « Désolé pour le
#: retard », « Je n'arrive pas à dormir » → « I can't sleep » passaient pour des refus, et tous les
#: traducteurs étaient écartés l'un après l'autre).
_REFUSAL_OPENING = re.compile(
    r"^\W*(?:i[' ’]?m sorry|i am sorry|sorry|i can(?:no|[' ’])t|i can not|i[' ’]?m unable|"
    r"i am unable|i won[' ’]t|unfortunately|as an ai|désolée?|je suis désolée?|je ne peux pas|"
    r"je ne suis pas en mesure|je regrette|malheureusement|en tant qu[' ’]ia)(?!\w)", re.IGNORECASE)
_REFUSAL_SUBJECT = re.compile(
    r"translat|tradui|traduct|übersetz|\bas an ai\b|en tant qu[' ’]ia|language model|"
    r"modèle de langage|this (?:text|content|request)|ce (?:texte|contenu)|cette demande",
    re.IGNORECASE)


def refusal_reply(source: str, reply: str) -> bool:
    """`reply` REFUSE-t-il de traduire `source` ? Vrai quand la réponse s'ouvre sur une excuse ou un
    empêchement ET parle de la tâche (traduire, ce texte, le modèle) — ce que le texte source ne
    faisait pas : traduire « Je ne peux pas traduire ce texte » n'est pas un refus."""
    reply = reply or ''
    return (bool(_REFUSAL_OPENING.match(reply)) and bool(_REFUSAL_SUBJECT.search(reply))
            and not _REFUSAL_SUBJECT.search(source or ''))


def _draws(user) -> bool:
    """Le traducteur se TIRE-t-il pour `user` ? Pour un compte connecté, et pour le système (`None`,
    2026-12-24) ; jamais pour un visiteur non connecté."""
    return user is None or bool(getattr(user, 'is_authenticated', False))


def pair_fallback_said(pair: str, report: dict) -> str:
    """La phrase qui dit qu'un tirage de traducteur pour `pair` s'est rabattu sur un groupe plus large
    (`auto_model.group_fallback_said`), '' sinon — et le repli CONSIGNÉ au journal de l'instance
    (`logger.info`), une ligne par tirage qui se rabat : la décision 5 de Fabien (2026-12-25) le veut
    dit ET consigné."""
    if not pair or not report:
        return ''
    from wama.common.utils.auto_model import group_fallback_said
    said = group_fallback_said(pair, report)
    if said:
        logger.info('[translator] %s', said)
    return said


def drawn_translator(user, report: dict = None, exclude=(), pair: str = '') -> str:
    """Le traducteur d'un appel qui n'en désigne aucun : pour un compte CONNU, le tirage commun de
    la tâche `translation` (`llm_utils.drawn_llm`, distants que son profil ouvre au tirage
    automatique) — et pour le système (`user=None`, ses clés d'instance partagées, 2026-12-24) ;
    `LOCAL_MODEL` pour un visiteur non connecté ou quand le tirage ne rend rien. Mesuré à l'écriture
    (2026-12-20, 22 comptes actifs) : il rend à chacun le modèle qui le servait déjà — le distant
    figé pour les 4 comptes que la garde acceptait, le local pour les 18 en « 100 % local », qui
    n'essaient plus d'abord un distant refusé. `report` : celui du tirage (la photo des tirages,
    famille `service`). `exclude` : les traducteurs déjà essayés pour ce texte (la bascule,
    `TranslatorService.translate`) — le local n'est rendu que s'il n'y est pas, '' sinon.
    `pair` (2026-12-25, décision de Fabien : « la comparaison devrait se faire par couple de
    langues ») : la paire de la traduction (`translation_group`, `en-pl`) — le tirage classe sur les
    phrases de CETTE paire quand deux traducteurs au moins y sont notés, sur toute la note sinon."""
    exclude = set(exclude or ())
    drawn = ''
    if _draws(user):
        from wama.common.utils.llm_utils import drawn_llm
        drawn = drawn_llm(user, task=TRANSLATION_TASK, report=report, exclude=exclude,
                          **({'item_group': pair} if pair else {}))
    if drawn and drawn not in exclude:
        return drawn
    return LOCAL_MODEL if LOCAL_MODEL not in exclude else ''


def answer_bound(text: str, capabilities: dict) -> int:
    """Le budget de réponse d'un traducteur distant pour `text` : la marge du raisonnement, sauf pour un
    modèle déclaré SANS raisonnement (Albert et ILaaS ne le disent pas toujours : deepseek raisonne sans
    que sa ligne le porte) ; jamais plus de la moitié de la fenêtre déclarée, la consigne y tient aussi."""
    margin = REMOTE_MARGIN_TOKENS if capabilities.get('thinking') is False else REMOTE_REASONING_MARGIN_TOKENS
    window = int(capabilities.get('context_length') or 0)
    return min(len(text) + margin, window // 2) if window else len(text) + margin


def whole_answer(model: str, call) -> tuple:
    """`(texte, None)` ou `(None, erreur)` de `call(outcome)` — une réponse COUPÉE à sa longueur maximale
    n'est jamais une traduction : c'est l'échec d'un modèle qui ne s'arrête pas
    (`network_retry.MODEL_ENDLESS_TEXT`)."""
    from wama.common.utils.network_retry import MODEL_ENDLESS_TEXT
    outcome = {}
    out, err = call(outcome)
    if outcome.get('cut'):
        return None, f'{model} {MODEL_ENDLESS_TEXT} (réponse coupée à sa longueur maximale)'
    return out, err


def _ollama_answer(model_id: str, messages: list, temperature, timeout) -> tuple:
    """Une traduction par un modèle d'Ollama, entière ou en échec (`whole_answer`)."""
    from wama.common.services.resource_governor import pipeline_keep_alive
    from wama.common.utils.llm_utils import llm_chat
    # keep_alive piloté par le gouverneur : '0' en mode dépannage GPU (décharge Ollama sitôt la
    # réponse — la traduction précède souvent une génération GPU lourde), None sinon (défaut
    # Ollama, comportement nominal).
    bound = LOCAL_ANSWER_TOKENS + sum(len(one['content']) for one in messages)
    return whole_answer(model_id, lambda outcome: llm_chat(
        messages=messages, provider='ollama', model=model_id, num_predict=bound, think=False,
        timeout=timeout, keep_alive=pipeline_keep_alive(), temperature=temperature, outcome=outcome,
        stream=False))          # le délai borne la génération entière : le service en répond à l'appelant


def local_chat(prompt: str, *, temperature, timeout) -> tuple:
    """La consigne `prompt` traduite par le modèle LOCAL (`LOCAL_MODEL`, Ollama hôte) —
    `(texte, None)` ou `(None, erreur)`. Le seul appel au traducteur local : le service de
    traduction l'exécute, et l'appelant aussi quand le service ne répond pas."""
    from wama.common.utils.model_keys import split_key
    return _ollama_answer(split_key(LOCAL_MODEL)[1], [{"role": "user", "content": prompt}],
                          temperature, timeout)


class TranslatorService:
    def __init__(self, model: str = '', glossary=None, use_cache: bool = True,
                 user=None, temperature=_STEADY, relay=None, twins=True):
        from wama.common.utils.model_keys import catalog_key
        chosen = (model or '').strip()
        #: `relay` : le traducteur passe-t-il au SUIVANT s'il ne répond pas (`translate`) ? Vrai pour
        #: un traducteur TIRÉ — sans `model`, ou une clé que l'appelant a tirée pour une card en
        #: « auto » (il le dit : `relay=True`) ; faux pour un modèle CHOISI, qui ne passe qu'au MÊME
        #: modèle servi ailleurs puis échoue en le disant — la règle de tout process
        #: (`auto_model.play_chosen_model`, 2026-12-23) et de l'assistant.
        self.relay = (not chosen) if relay is None else bool(relay)
        #: `twins` : un modèle choisi passe-t-il au même modèle servi ailleurs ? Faux pour un banc qui
        #: RANGE sa mesure : une note est celle d'UNE ligne du catalogue.
        self.twins = bool(twins)
        #: Les traducteurs qui n'ont pas servi : `[{'model', 'error'}]`, dans l'ordre.
        self.relays = []
        #: Le service TIRE-t-il son traducteur (aucun modèle désigné) ? Le tirage se fait alors à la
        #: TRADUCTION, pour sa paire de langues (2026-12-25, décision de Fabien : « la comparaison
        #: devrait se faire par couple de langues ») — une fois par paire (`_pair_models`, '' pour une
        #: langue inconnue : le tirage sans paire), et le traducteur qui a répondu reste celui de la
        #: paire pour les textes suivants. Lu avant toute traduction, `model` est le tirage sans
        #: paire, comme avant.
        self._drawn = not chosen
        self._pair_models = {}
        #: Ce que le tirage d'une paire a DIT : `{paire: (modèle tiré, phrase)}` quand trop peu de traducteurs sont
        #: notés sur la paire et que le tirage a classé sur un groupe plus large (décision 5 de Fabien,
        #: 2026-12-25 : « pas en silence ») — rendu par `translate` (`notice`).
        self.draw_notices = {}
        self.user = user
        # Un nom Ollama nu (`translategemma:12b`, la forme d'avant) reste accepté.
        self._model = catalog_key(chosen, 'ollama') if chosen else ''
        self.glossary = list(glossary or [])
        self.use_cache = use_cache
        # `STEADY_TEMPERATURE` pour la traduction de prompts (sans réglage) ; une app dont la card
        # porte le réglage passe la sienne, None = celle du modèle (2026-10-21).
        self.temperature = temperature

    @property
    def model(self) -> str:
        """La clé du traducteur : le modèle désigné, celui qui a servi la dernière traduction, ou
        — lu avant toute traduction — le tirage sans paire (`drawn_translator`)."""
        if not self._model:
            self._model = self._drawn_for('')
        return self._model

    @model.setter
    def model(self, key):
        self._model = key

    def _drawn_for(self, pair: str) -> str:
        """Le traducteur tiré pour la paire `pair` ('' : sans paire) — une fois par paire pour ce
        service."""
        if pair not in self._pair_models:
            from wama.common.utils.model_keys import catalog_key
            heard = {}
            self._pair_models[pair] = catalog_key(
                drawn_translator(self.user, report=heard, **({'pair': pair} if pair else {})), 'ollama')
            self._note_draw(pair, self._pair_models[pair], heard)
        return self._pair_models[pair]

    def _note_draw(self, pair: str, key: str, heard: dict) -> None:
        """L'avis d'un tirage pour `pair`, attaché au modèle qu'il a TIRÉ (`key`) — l'avis le nomme :
        il ne se rend que quand ce modèle répond (seconde et troisième relectures à neuf, 2026-12-26).
        Un tirage qui n'a rien à dire efface l'avis d'un tirage précédent de la paire."""
        said = pair_fallback_said(pair, heard)
        if said:
            self.draw_notices[pair] = (key, said)
        else:
            self.draw_notices.pop(pair, None)

    # ── public ───────────────────────────────────────────────────────────────
    def translate(self, text: str, source_lang: str, target_lang: str, glossary=None,
                  timeout: int = 120, on_chunk=None):
        """Traduit `text` de source_lang → target_lang. Retourne {'ok', 'text'|'error', 'cached',
        'model', 'relays'}.

        AUCUN REFUS (2026-12-22, décision de Fabien : « de la même façon que l'assistant switch les
        modèles et fournisseurs jusqu'à en trouver un qui répond, il faut reprendre ce fonctionnement
        pour la traduction ») : un traducteur TIRÉ qui échoue (panne, limite de débit, délai, réponse
        vide ou qui refuse — `refusal_reply`) est écarté, et le tirage COMMUN de la tâche se rejoue
        sans lui — local compris, la note de panne posée par l'appel l'écarte aussi des autres
        tirages, comme pour l'assistant. La boucle et sa borne sont celles de tout modèle tiré
        (`auto_model.play_drawn_model`, `MAX_DRAWN_MODELS`) ; un modèle CHOISI ne passe qu'au MÊME
        modèle servi ailleurs (`play_chosen_model`, 2026-12-23), puis échoue en le disant, comme le
        modèle choisi de l'assistant (`relay`, `twins`). Un texte ne mêle pas deux traducteurs : la
        bascule le reprend du début. `ok` faux quand aucun n'a répondu."""
        text = text or ''
        if not text.strip() or not target_lang or source_lang == target_lang:
            return {'ok': True, 'text': text, 'cached': False}  # passthrough

        gloss = list(self.glossary) + list(glossary or [])
        relays = []
        # La paire de CETTE traduction (« auto » : aucune) — le tirage et sa bascule classent sur ses
        # phrases (`drawn_translator(pair=)`, 2026-12-25).
        pair = translation_group(source_lang, target_lang)

        def play(key):
            self.model = key
            res = self._translate_with(key, text, source_lang, target_lang, gloss, timeout, on_chunk)
            if res['ok']:
                # L'avis d'un tirage nomme le modèle TIRÉ : il ne se rend que si c'est lui qui a
                # répondu (`_note_draw`) — un relais rend celui de son propre tirage.
                noted = self.draw_notices.get(pair) if self._drawn else None
                notice = noted[1] if noted and noted[0] == key else ''
                if self._drawn:
                    self._pair_models[pair] = key   # le traducteur qui a répondu sert la suite
                return {**res, 'relays': relays, **({'notice': notice} if notice else {})}
            relays.append({'model': key, 'error': res.get('error') or 'réponse vide'})
            self.relays.append(relays[-1])
            raise RuntimeError(relays[-1]['error'])

        first = self._drawn_for(pair) if self._drawn else self.model
        try:
            if not self.relay:
                if not self.twins:
                    return play(first)
                from wama.common.utils.auto_model import play_chosen_model
                return play_chosen_model(first, play, user=self.user)
            from wama.common.utils.auto_model import play_drawn_model

            def relay_draw(failed):
                # Le tirage de relais a son propre avis : son repli de groupe se dit aussi.
                heard = {}
                key = drawn_translator(self.user, report=heard, exclude=failed,
                                       **({'pair': pair} if pair else {}))
                if key:
                    self._note_draw(pair, key, heard)
                return key
            return play_drawn_model(lambda failed: relay_draw(failed) if failed else first, play)
        except RuntimeError:
            if not relays:          # pas un traducteur qui n'a pas répondu : une panne d'ailleurs
                raise
            said = ' ; '.join(f"{one['model']} : {one['error']}" for one in relays)
            return {'ok': False, 'error': (f"aucun traducteur n'a répondu ({said})" if self.relay
                                           else said),
                    'cached': False, 'model': self.model, 'relays': relays}

    def _translate_with(self, model, text, source_lang, target_lang, gloss, timeout, on_chunk):
        """`text` traduit par le seul traducteur `model` (cache compris), morceau par morceau. Un refus
        mis en cache avant sa détection (2026-12-22) ne se ressert pas : il se retraduit."""
        ckey = self._cache_key(text, source_lang, target_lang, gloss, self._tagged())
        if self.use_cache:
            cached = self._cache_get(ckey)
            if cached is not None and not refusal_reply(text, cached):
                return {'ok': True, 'text': cached, 'cached': True, 'model': model}
        translated = ''
        for glue, ch in self._chunk(text):
            res = self._translate_chunk(ch, source_lang, target_lang, gloss, timeout)
            if res['ok'] and refusal_reply(ch, res['text']):
                res = {'ok': False, 'cached': False,
                       'error': f"refus du modèle : « {res['text'][:80]} »"}
            if not res['ok']:
                return res
            if translated and not glue:
                # Coupé là où la source ne met pas d'espace (chinois, japonais) : la traduction, elle, en veut
                # une, sauf vers une écriture qui n'en met pas non plus.
                from wama.common.utils.subtitles import unspaced
                glue = '' if unspaced(translated, res['text']) else ' '
            translated += glue + res['text']
            if on_chunk is not None:
                on_chunk(translated)
        if self.use_cache:
            self._cache_set(ckey, translated)
        return {'ok': True, 'text': translated, 'cached': False, 'model': model}

    def _tagged(self) -> str:
        # Une température RÉGLÉE entre dans la clé (deux températures ne rendent pas la même
        # traduction) ; sans réglage, la clé d'avant — le cache existant reste valable. Sauf en local :
        # le cache d'avant le 2026-12-27 garde des traductions coupées à 1 500 jetons (« entière »).
        tag = f'{self.model}@whole' if self.model.startswith('ollama:') else self.model
        return tag if self.temperature is _STEADY else f"{tag}@t={self.temperature}"

    def translate_input(self, routing, text, input_lang, **kw):
        """Traduit l'entrée AVANT le run si la décision l'exige ([[lang_routing]])."""
        if not routing.get('input_translate'):
            return {'ok': True, 'text': text, 'cached': False, 'applied': False}
        r = self.translate(text, input_lang, routing['input_pivot'], **kw)
        r['applied'] = r.get('ok', False)
        return r

    # `translate_output` RETIRÉ le 2026-12-23 (`REMOVAL_LEDGER`, accord de Fabien) : aucun appelant
    # depuis sa naissance ; la sortie se traduit par le process commun « Traduction »
    # (`translation_process`), qui décide par la langue MESURÉE du texte rédigé.

    # ── interne ──────────────────────────────────────────────────────────────
    def _translate_chunk(self, text, source_lang, target_lang, glossary, timeout):
        from wama.common.utils.llm_utils import STEADY_TEMPERATURE
        temperature = STEADY_TEMPERATURE if self.temperature is _STEADY else self.temperature
        gloss_line = ""
        if glossary:
            gloss_line = ("\nNe traduis PAS ces termes (garde-les tels quels) : "
                          + ", ".join(glossary) + ".")
        # Les langues se nomment par leur CODE ISO 639-1, et dit comme tel ; une source inconnue
        # (« auto », la valeur par défaut du Translator) se fait DÉTECTER. Mesuré le 2026-10-16 sur
        # translategemma, 3 textes × 3 cibles : « de « auto » vers « en » » rendait le texte source
        # INCHANGÉ, « vers « en » » ratait 4 cas sur 9 (texte inchangé, ou en néerlandais) ; la
        # forme ci-dessous, 9 sur 9.
        if (source_lang or 'auto') == 'auto':
            direction = (f"dans la langue de code ISO 639-1 « {target_lang} » (détecte toi-même "
                         "la langue d'origine)")
        else:
            direction = (f"de la langue de code ISO 639-1 « {source_lang} » vers la langue de "
                         f"code « {target_lang} »")
        # Un texte BALISÉ de sa mise en forme (`document_text`, `<t1>…</t1>` autour d'un passage
        # en gras, en italique…) : la consigne ne s'ajoute qu'à lui — celle d'un texte nu, et donc
        # son cache, ne changent pas (2026-10-29).
        markup_line = ""
        if _MARKUP.search(text):
            markup_line = ("\nLe texte porte des balises <t1>…</t1>, <t2>…</t2>… autour de "
                           "passages mis en forme : garde chacune, à l'identique, autour des mots "
                           "qui traduisent ce passage ; n'en ajoute ni n'en retire aucune.")
        prompt = (
            f"Traduis le texte suivant {direction}.\n"
            f"Rends UNIQUEMENT la traduction, sans commentaire ni guillemets.{gloss_line}"
            f"{markup_line}\n\n"
            f"{text}"
        )
        from wama.common.utils.model_keys import split_key
        source, model_id = split_key(self.model)
        messages = [{"role": "user", "content": prompt}]
        if self.model == LOCAL_MODEL:
            # Le traducteur local, par le SERVICE de traduction quand il répond, sinon ici —
            # le patron des services de vecteurs et de TensorFlow (`translation.service_client`).
            from wama.common.translation import service_client
            answer = service_client.translate(prompt, temperature=temperature, timeout=timeout)
            out, err = answer if answer is not None else local_chat(
                prompt, temperature=temperature, timeout=timeout)
        elif source == 'ollama':
            out, err = _ollama_answer(model_id, messages, temperature, timeout)
        else:
            out, err = self._remote_answer(messages, text, timeout, temperature)
        if err or not out:
            return {'ok': False, 'error': err or 'réponse vide', 'cached': False}
        return {'ok': True, 'text': out.strip(), 'cached': False}

    def _remote_answer(self, messages, text, timeout, temperature) -> tuple:
        """La réponse d'un traducteur DISTANT, reçue EN FLUX et bornée (2026-12-27, accord de Fabien) —
        `(texte, None)` ou `(None, erreur)`. Demandée d'un bloc, la réponse sans fin d'un modèle en boucle
        était coupée par la passerelle du fournisseur : « Connection error », donc une panne d'ILaaS entier,
        relancée sans fin (llama-3.1-8b, FLORES+ en-cs/734). En flux, `litellm` reconnaît le passage répété
        en une trentaine de secondes ; une boucle qu'il ne voit pas s'arrête à la borne. Les deux sont un
        échec du MODÈLE (`network_retry.MODEL_ENDLESS_TEXT`) : le traducteur tiré passe au suivant, un banc
        le compte au modèle."""
        from wama.common.utils.llm_utils import chat_with_catalog_model
        bound = answer_bound(text, self._capabilities())
        return whole_answer(self.model, lambda outcome: chat_with_catalog_model(
            self.model, messages, user=self.user, think=False, timeout=timeout, temperature=temperature,
            num_predict=bound, on_delta=lambda fragment: None, outcome=outcome))

    def _capabilities(self) -> dict:
        """Ce que le catalogue déclare du traducteur, {} sans ligne ou sans base."""
        try:
            from wama.model_manager.models import AIModel
            row = AIModel.objects.filter(model_key=self.model).values_list('capabilities', flat=True).first()
            return row or {}
        except Exception:  # noqa: BLE001 — catalogue illisible
            return {}

    @staticmethod
    def _chunk(text):
        """`[(jonction, morceau)]` — des paragraphes regroupés sous `_CHUNK_CHARS` ; un paragraphe plus long
        se coupe entre deux lignes, sinon deux phrases (`llm_utils.review_chunks`), et la jonction garde ce qui
        séparait les deux bouts. Jusqu'au 2026-12-27 il partait entier : en local, 25 000 caractères
        dépassaient le délai à chaque relance."""
        if len(text) <= _CHUNK_CHARS:
            return [('', text)]
        from wama.common.utils.llm_utils import review_chunks
        chunks, glue = [], ''
        for index, para in enumerate(text.split('\n\n')):
            glue += '\n\n' if index else ''
            if chunks and len(chunks[-1][1]) + len(glue) + len(para) <= _CHUNK_CHARS:
                chunks[-1], glue = (chunks[-1][0], chunks[-1][1] + glue + para), ''
                continue
            parts = [para] if len(para) <= _CHUNK_CHARS else [
                part for _place, part in review_chunks(para, _CHUNK_CHARS)]
            for part in parts:
                body = part.rstrip()
                if body:
                    chunks.append((glue, body))
                    glue = part[len(body):]
        return chunks

    @staticmethod
    def _cache_key(text, src, tgt, glossary, model=LOCAL_MODEL):
        # Le MODÈLE fait partie de la clé : deux modèles ne rendent pas la même traduction. La
        # CONSIGNE aussi, par sa version : une consigne corrigée ne doit pas resservir 30 jours ce
        # que l'ancienne rendait de faux (2026-10-16, « auto » rendu non traduit).
        h = hashlib.sha256(f"{PROMPT_VERSION}|{model}|{src}|{tgt}|{','.join(sorted(glossary))}|"
                           f"{text}".encode('utf-8')).hexdigest()
        return f"wama:translate:{h}"

    @staticmethod
    def _cache_get(key):
        try:
            from django.core.cache import cache
            return cache.get(key)
        except Exception:
            return None

    @staticmethod
    def _cache_set(key, value, ttl=2592000):  # 30 j
        try:
            from django.core.cache import cache
            cache.set(key, value, ttl)
        except Exception:
            pass


# ── L'API ÉTROITE de la brique (2026-10-28) ──────────────────────────────────────────────────
# Ce qu'une app appelle — et ce que le rôle `codegen` voit quand le modèle requis est un
# spécialiste de la traduction (`run_codegen.BRICKS_BY_TRIGGER`). Deux fonctions à signature
# explicite (le rôle juge ses appels par elle), qui LÈVENT avec le motif : une traduction ratée
# fait échouer l'élément en le disant, jamais un texte rendu à moitié.

def glossary_terms(glossary) -> list:
    """Les termes d'un glossaire : une liste telle quelle, un TEXTE un terme par ligne (la forme
    du champ « Glossaire » d'une card). Sans cette lecture, un texte passé tel quel devenait une
    liste de CARACTÈRES à ne pas traduire."""
    if isinstance(glossary, str):
        return [line.strip() for line in glossary.splitlines() if line.strip()]
    return [str(term).strip() for term in glossary or [] if str(term).strip()]


def translate_text(text: str, source_language: str, target_language: str, *,
                   model: str = "", user=None, glossary=None, on_chunk=None,
                   timeout: int = 120) -> str:
    """La traduction de `text`. `model` : une clé de catalogue (vide = le tirage de la tâche pour le compte, `drawn_translator`) ;
    `source_language` « auto » ou vide : la langue d'origine se détecte ; `glossary` : les termes
    à garder tels quels (liste, ou texte un terme par ligne) ; `on_chunk(texte traduit jusqu'ici)`
    après chaque morceau."""
    result = TranslatorService(model=model, user=user).translate(
        text or '', source_language, target_language, glossary=glossary_terms(glossary),
        timeout=timeout, on_chunk=on_chunk)
    if not result.get('ok'):
        raise RuntimeError(f"Traduction impossible : {result.get('error') or 'réponse vide'}")
    return result['text']


def _keep_final_stop(source: str, translated: str) -> str:
    """La traduction sans le point final que la source n'avait pas : le modèle en ajoute à une
    étiquette de figure ou à un titre (« Moyenne spatiale. », mesuré le 2026-10-29). Une
    ponctuation finale de la source, des points de suspension, restent."""
    if _MARKUP.sub('', source).rstrip().endswith(('.', '…', ':', ';', '!', '?')):
        return translated
    match = re.search(r'(?<!\.)\.((?:\s*</t\d+>)*\s*)$', translated, re.IGNORECASE)
    return translated[:match.start()] + match.group(1) if match else translated


def _runaway(source: str, translated: str) -> bool:
    """Une « traduction » sans commune mesure avec un passage COURT : le modèle a commenté ou
    inventé au lieu de traduire (une étiquette de figure rendue en paragraphe). Le passage garde
    alors son texte d'origine — un mot non traduit vaut mieux qu'un pavé à sa place."""
    bare, out = _MARKUP.sub('', source).strip(), _MARKUP.sub('', translated).strip()
    return len(bare) <= 40 and len(out) > 3 * len(bare) + 20


def translate_document(path, out_path, source_language: str, target_language: str, *,
                       model: str = "", user=None, glossary=None, on_chunk=None,
                       progress_callback=None, timeout: int = 120, ocr=None) -> str:
    """Le document `path` TRADUIT dans `out_path`, sa forme d'origine conservée (même format :
    TXT, MD, DOCX, PDF à texte natif) — chaque bloc traduit et réécrit à sa place par la couche
    texte commune (`document_text`, unité `block`). Rend `out_path`.

    `on_chunk(texte traduit jusqu'ici)` : l'aperçu « pendant » ; `progress_callback(pourcent)`
    après chaque bloc. `ocr` (2026-10-29) : les lignes des pages sans couche texte
    (`document_text.read_pages_without_text`, le process « OCR » de l'app) — elles se traduisent
    et se réécrivent comme les autres, les pixels du scan effacés dessous. Un document sans texte
    ni OCR LÈVE : c'est l'OCR qu'il lui faut.

    Chaque bloc part BALISÉ de sa mise en forme (`markup=True` : un mot en gras, en italique, en
    exposant garde la sienne dans la traduction) ; l'aperçu, lui, est le texte nu."""
    from wama.common.utils.document_text import read_segments, strip_markup, write_replacements
    service = TranslatorService(model=model, user=user)
    glossary = glossary_terms(glossary)
    segments = read_segments(path, unit='block', markup=True, ocr=ocr)
    # Moins de deux lettres (la lettre d'un axe, une variable, une unité d'un caractère) : rien à
    # traduire — envoyé seul au modèle, « R » revenait en paragraphe (mesuré le 2026-10-29).
    todo = [i for i, segment in enumerate(segments)
            if sum(c.isalpha() for c in strip_markup(segment)) >= 2]
    if not todo:
        raise ValueError("Rien à traduire : le document n'a pas de texte lisible — un PDF scanné "
                         "se lit par l'OCR des scans et des images")
    replacements, done = {}, []
    for count, index in enumerate(todo, 1):
        segment = segments[index]
        core = segment.strip()
        start = len(segment) - len(segment.lstrip())
        relay = (None if on_chunk is None
                 else lambda partial: on_chunk('\n\n'.join(done + [strip_markup(partial)])))
        result = service.translate(core, source_language, target_language, glossary=glossary,
                                   timeout=timeout, on_chunk=relay)
        if not result.get('ok'):
            raise RuntimeError(f"Traduction impossible : {result.get('error') or 'réponse vide'}")
        translated = _keep_final_stop(core, result['text'])
        if _runaway(core, translated):
            translated = core
        replacements[index] = [(start, start + len(core), translated)]
        done.append(strip_markup(translated))
        if on_chunk is not None:
            on_chunk('\n\n'.join(done))
        if progress_callback is not None:
            progress_callback(count * 100 // len(todo))
    return write_replacements(path, out_path, replacements, unit='block', markup=True, ocr=ocr)
