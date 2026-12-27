"""
Les DÉMONSTRATIONS REJOUÉES — un scénario DÉCLARÉ par son app, trois lecteurs (`ROADMAP §30.5`, 2026-12-27).

Fabien, 2026-12-26 : *« programmer des scénarios qui se joueraient sur des médias et données témoins […] le
scénario ne ferait que faire la démonstration de ce qui aurait déjà été processé […] on évite d'introduire des
temps de process »*. Une démonstration est donc une DÉCLARATION (`Demo` : des cards, des étapes), pas une vidéo :

  1. dans la PAGE (`common/js/wama-demo.js`), la vraie page de l'app, un pointeur visible, une légende ; le temps
     est l'axe commun, les commandes le transport et son clavier ;
  2. la NUIT (`services/ui_smoke_demo.py`), Playwright joue la même déclaration : une démonstration que
     l'interface a dépassée rougit au matin ;
  3. en VIDÉO, par le skill `video-gestes`, qui filme n'importe quel scénario nocturne.

LE REJEU NE LANCE NI N'ÉCRIT RIEN. Les cards appartiennent au compte « Démo » (`DEMO_USERNAME`), déjà traitées
(`prepare`). Deux verrous : la page n'envoie aucune requête qui écrit, et le serveur refuse celles qui viendraient
d'une page de démonstration (`DemoReplayMiddleware`).

QUI LIT CES CARDS — une règle nommée, pas un partage public. Une card publique entre dans la file de TOUS les
comptes (`batch_common.build_batches_list`) : un classeur « Démo » public aurait ajouté ses cards à chaque file de
WAMA. Ici, chacun LIT par leur adresse les cards que montrent les démonstrations déclarées, et leurs fichiers
(`demo_rows`, `is_demo_file`) — un visiteur sans compte aussi (décision de Fabien, 2026-12-27) : rien d'autre du
compte « Démo » ne s'ouvre. La file ne les montre que sur la page de démonstration (`queue_scope`), où elle ne
montre qu'elles.

Une app déclare ses démonstrations dans son module `demos.py`, inscrit par son `ready()` :

    from wama.common.services.demo_replay import add_demo_registrar
    add_demo_registrar('wama.converter.demos:register_demos')
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib
import json
import logging
import threading
import time
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from typing import Mapping, Optional
from urllib.parse import parse_qs, urlsplit

from wama.common.utils.request_memo import memo_per_page

logger = logging.getLogger(__name__)

#: Le compte à qui appartiennent les cards rejouées. Le préfixe `wama_` en fait un compte technique
#: (`permissions.account_kind`), hors des pages d'usage ; ses rares traitements, réels, comptent dans les durées
#: typiques. ⚠ Pas dans `nightly_tests.TEST_USERNAMES` : le
#: ménage nocturne efface les cards et les fichiers témoins de ces comptes-là.
DEMO_USERNAME = 'wama_demo'
#: Le paramètre d'adresse qui ouvre une page en démonstration : `/converter/?demo=convert_image`.
PARAM = 'demo'
READ_METHODS = ('GET', 'HEAD', 'OPTIONS')

#: Les gestes d'une étape, ceux que le lecteur sait jouer.
GESTURES = {
    'point': "le pointeur désigne la cible, rien d'autre",
    'click': "un vrai clic : la page réagit (ouvrir une modale, un aperçu)",
    'press': "le pointeur appuie, la page ne reçoit rien (un geste qui écrirait)",
    'choose': "une liste prend la valeur `value`",
    'type': "un champ reçoit le texte `value`, lettre après lettre",
    'process': "le pointeur appuie sur ▶, la progression de la card se REJOUE, puis `becomes`",
}
#: L'état où une card du compte « Démo » est tenue.
READY, DONE = 'ready', 'done'

SETTINGS_APP = 'demo_replay'


@dataclass(frozen=True)
class DemoCard:
    """Une card du scénario : son média témoin (`'module:fonction'` → octets), ses réglages, l'état où elle est
    tenue. Plusieurs cards du même média sont les MOMENTS d'un même élément (arrivé, réglé, traité)."""
    key: str
    file_name: str
    media: str
    state: str = READY
    settings: Mapping = field(default_factory=dict)


@dataclass(frozen=True)
class DemoStep:
    """Une étape : ce qu'elle désigne (`target`, un sélecteur que lisent déjà les gestes nocturnes, jamais une
    position ; `{clé}` y vaut la card de ce nom), le geste, la légende.

    `shows`   : ce qui doit être à l'écran après le geste — le lecteur l'attend, la nuit l'exige ;
    `becomes` : `(avant, après)`, deux cards : le geste remplace la première par la seconde ;
    `closes`  : refermer ce qui est ouvert (modale, aperçu) en entrant dans l'étape ;
    `seconds` : sa durée ; sans elle, le temps de lire la légende."""
    caption: str
    target: str
    gesture: str = 'point'
    value: str = ''
    shows: str = ''
    becomes: tuple = ()
    closes: bool = False
    seconds: float = 0.0

    @property
    def duration(self) -> float:
        # Aller à la cible, puis lire : quinze signes par seconde, jamais moins de trois secondes.
        return self.seconds or round(max(3.0, 1.2 + len(self.caption) / 15), 1)


@dataclass(frozen=True)
class Demo:
    """Une démonstration. `page` : le nom de route de la page jouée ; `surface` : la file des cards (l'app sauf
    pour une app à plusieurs domaines)."""
    id: str
    app: str
    title: str
    page: str
    cards: tuple
    steps: tuple
    summary: str = ''
    surface: str = ''

    @property
    def duration(self) -> float:
        return round(sum(s.duration for s in self.steps), 1)

    @property
    def url(self) -> str:
        from django.urls import reverse
        return f'{reverse(self.page)}?{PARAM}={self.id}'


# ── Le registre ──────────────────────────────────────────────────────────────────────────────────

_DEMOS: dict = {}
_REGISTRARS: list = []
#: Les déclarations en échec : une app sans démonstration parce que la sienne est fautive ne se voit nulle part
#: ailleurs. `tests_demo_replay` exige cette liste vide.
FAILED_REGISTRARS: list = []
_LOADING = threading.RLock()


def problems_of(demo: Demo) -> list:
    """Ce qui empêcherait de jouer cette déclaration, en phrases — vide quand elle se tient."""
    found, cards = [], {c.key for c in demo.cards}
    if not demo.steps:
        found.append('aucune étape')
    if len(cards) != len(demo.cards):
        found.append('deux cards portent la même clé')
    for card in demo.cards:
        if card.state not in (READY, DONE):
            found.append(f'card {card.key} : état inconnu {card.state!r}')
    for number, step in enumerate(demo.steps, 1):
        where = f'étape {number}'
        if step.gesture not in GESTURES:
            found.append(f'{where} : geste inconnu {step.gesture!r}')
        if step.gesture in ('choose', 'type') and not step.value:
            found.append(f'{where} : un geste {step.gesture!r} demande sa valeur')
        if step.gesture == 'process' and not step.becomes:
            found.append(f'{where} : un traitement rejoué demande la card qu\'il devient')
        if not step.caption.strip():
            found.append(f'{where} : pas de légende')
        if step.becomes and (len(step.becomes) != 2 or not set(step.becomes) <= cards):
            found.append(f'{where} : cards inconnues {step.becomes!r}')
        for selector in (step.target, step.shows):
            unknown = _keys_named(selector) - cards
            if unknown:
                found.append(f'{where} : cards inconnues {sorted(unknown)}')
        if not step.target:
            found.append(f'{where} : aucune cible')
    return found


def register_demo(demo: Demo) -> Demo:
    problems = problems_of(demo)
    if problems:
        raise ValueError(f'démonstration {demo.app}.{demo.id} : ' + ' ; '.join(problems))
    _DEMOS[(demo.app, demo.id)] = demo
    return demo


def add_demo_registrar(registrar: str) -> None:
    """Inscrit `'module:fonction'`, importé au premier usage du registre : le `ready()` d'une app n'importe rien
    (la règle de `nightly_tests.add_registrar`)."""
    if registrar not in _REGISTRARS:
        _REGISTRARS.append(registrar)


def all_demos(app: str = '') -> list:
    """Les démonstrations déclarées, dans l'ordre d'inscription — d'une app, ou de toutes."""
    with _LOADING:      # un second fil attend que le premier ait fini de lire, au lieu de voir un registre vide
        while _REGISTRARS:
            registrar = _REGISTRARS.pop(0)
            module, _, name = registrar.partition(':')
            try:
                getattr(importlib.import_module(module), name)()
            except Exception:
                # Une déclaration fautive ne prive pas les autres apps.
                FAILED_REGISTRARS.append(registrar)
                logger.warning('[démo] déclaration %s en échec', registrar, exc_info=True)
    return [d for d in _DEMOS.values() if not app or d.app == app]


def demo_of(app: str, demo_id: str) -> Optional[Demo]:
    return next((d for d in all_demos(app) if d.id == demo_id), None)


# ── Le compte « Démo » et ce qu'on en lit ────────────────────────────────────────────────────────

def is_demo_account(user) -> bool:
    return getattr(user, 'username', '') == DEMO_USERNAME


def demo_account(create: bool = False):
    """Le compte « Démo », ou None. `create` : le fait naître — sans mot de passe utilisable, avec les rôles
    métier du compte de test (`nightly_tests.get_test_user`), pour que les apps à préparer lui soient ouvertes."""
    from django.contrib.auth import get_user_model
    accounts = get_user_model().objects
    account = accounts.filter(username=DEMO_USERNAME).first()
    if account is None and create:
        from django.contrib.auth.models import Group

        from wama.accounts.permissions import GROUP_PREFIX
        account = accounts.create_user(DEMO_USERNAME, first_name='Démo')
        for role in ('communication', 'recherche'):
            account.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
    return account


@memo_per_page
def _shown_cards() -> dict:
    """`{modèle: {pk: fichiers}}` des cards que montrent les démonstrations DÉCLARÉES : ce que chacun en lit.
    Rien d'autre du compte « Démo » : ni une card déposée à côté, ni son dossier."""
    from wama.common.services.send_to import sorties_de
    from wama.common.utils.file_references import card_files
    shown: dict = {}
    for demo in all_demos():
        for row in cards_of(demo).values():
            files = {rel for _field, rel in card_files(row)}
            files.update(str(rel).replace('\\', '/') for rel in sorties_de(demo.surface or demo.app, row) or [])
            shown.setdefault(type(row), {})[row.pk] = files
    return shown


def demo_rows(model):
    """Les cards de démonstration que CHACUN lit par leur adresse, visiteur compris (décision de Fabien,
    2026-12-27). Lecture seule : aucun chemin qui modifie ne passe ici (`scoping.owned_or_404`,
    `editable_or_404`)."""
    return model._default_manager.filter(pk__in=_shown_cards().get(model) or ())


def is_demo_card(model, pk) -> bool:
    """Une démonstration déclarée montre-t-elle la card `pk` de `model` ?"""
    return pk in _shown_cards().get(model, ())


def is_demo_file(rel: str) -> bool:
    """Un fichier que porte ou produit une card de démonstration : lisible comme elle."""
    return any(rel in files for cards in _shown_cards().values() for files in cards.values())


# ── La page de démonstration ─────────────────────────────────────────────────────────────────────

#: La démonstration de la page en cours de rendu ; None partout ailleurs (`DemoReplayMiddleware`).
_shown: ContextVar = ContextVar('wama_demo_shown', default=None)


def demo_at(path: str, demo_id: str) -> Optional[Demo]:
    """La démonstration `demo_id` si `path` est bien la page où elle se joue."""
    from django.urls import NoReverseMatch, reverse

    from wama.accounts.permissions import app_id_for_path
    demo = demo_of(app_id_for_path(path) or '', demo_id) if demo_id else None
    try:
        return demo if demo is not None and reverse(demo.page) == path else None
    except NoReverseMatch:
        return None


def comes_from_a_demo(request) -> bool:
    """Cette requête part-elle d'une page de démonstration ? Le navigateur donne l'adresse entière de la page à
    sa propre origine (`Referrer-Policy: same-origin`)."""
    page = urlsplit(request.META.get('HTTP_REFERER') or '')
    named = parse_qs(page.query).get(PARAM)
    return bool(named) and demo_at(page.path, named[0]) is not None


def is_replaying() -> bool:
    """La page en cours de rendu est-elle une démonstration ? Elle ignore alors ce que le compte a choisi pour SA
    file (tri, filtre, classeur, onglet d'arrivée)."""
    return _shown.get() is not None


def queue_owner(user):
    """À qui est la file de la page en cours : `user`, ou le compte « Démo » sur une démonstration."""
    return (demo_account() or user) if is_replaying() else user


def queue_scope(user, batch_model):
    """`(compte, lots)` que la file de la page de démonstration montre à la place de ceux de `user` ; None partout
    ailleurs. Le compte rendu est « Démo » : ses cards s'affichent comme les siennes, sans « reçue de »."""
    demo = _shown.get()
    if demo is None:
        return None
    from wama.common.utils.batch_common import batch_of
    # Une page à plusieurs files (l'enhancer) demande la sienne à chacune : un lot n'est que du modèle demandé.
    lots = {lot.pk for lot in map(batch_of, cards_of(demo).values()) if isinstance(lot, batch_model)}
    return queue_owner(user), batch_model._default_manager.filter(pk__in=lots)


def page_payload(request) -> Optional[dict]:
    """Ce que la page donne au lecteur (`base.html`, `wama-demo.js`) ; None hors d'une démonstration."""
    demo = _shown.get()
    if demo is None:
        return None
    rows = cards_of(demo)
    selectors = {key: f'.wama-card[data-id="{row.pk}"]' for key, row in rows.items()}
    ready = len(rows) == len(demo.cards)
    return {
        'id': f'{demo.app}.{demo.id}', 'title': demo.title, 'leave': request.path, 'ready': ready,
        'steps': [{'caption': s.caption, 'gesture': s.gesture, 'value': s.value, 'closes': s.closes,
                   'seconds': s.duration, 'target': _filled(s.target, selectors),
                   'shows': _filled(s.shows, selectors),
                   'becomes': [selectors[k] for k in s.becomes], 'note': _replayed_note(s, rows)}
                  for s in demo.steps] if ready else [],
    }


def _replayed_note(step: DemoStep, rows: dict) -> str:
    """Un traitement rejoué dit sa vraie durée : l'accéléré ne doit pas passer pour une mesure."""
    if step.gesture != 'process':
        return ''
    took = getattr(rows[step.becomes[1]], 'processing_display', '')
    real = f' Durée réelle : {took}.' if took else ''
    return f'Traitement rejoué, sans attente.{real}'


def _keys_named(selector: str) -> set:
    import re
    return set(re.findall(r'\{(\w+)\}', selector or ''))


def _filled(selector: str, selectors: dict) -> str:
    for key in _keys_named(selector):
        selector = selector.replace('{%s}' % key, selectors[key])
    return selector


class DemoReplayMiddleware:
    """Sur une page de démonstration, la file est celle du scénario ; et rien de ce qui en part n'écrit — le
    second verrou, derrière celui de la page (`wama-demo.js`)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method not in READ_METHODS:
            if comes_from_a_demo(request):
                from django.http import JsonResponse
                said = "Une démonstration n'enregistre et ne lance rien. Quittez-la pour agir."
                return JsonResponse({'error': said, 'detail': said, 'demo': True}, status=403)
            return self.get_response(request)
        asked = request.GET.get(PARAM)
        demo = demo_at(request.path, asked) if asked else None
        if demo is None:
            return self.get_response(request)
        token = _shown.set(demo)
        try:
            return self.get_response(request)
        finally:
            _shown.reset(token)


# ── Préparer : les cards du compte « Démo », déjà traitées ───────────────────────────────────────

class DemoNotReady(Exception):
    """Une card n'a pas pu être préparée — la phrase dit laquelle et pourquoi."""


def _made_of(card: DemoCard) -> str:
    """L'empreinte de ce que la card DÉCLARE : un réglage changé la fait refaire. Les octets de son média ont la
    leur (`_drawn`), que seule la préparation calcule : une page ne redessine rien."""
    told = json.dumps({**asdict(card), 'settings': dict(card.settings)}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(told.encode()).hexdigest()[:16]


def _model_of(demo: Demo):
    from wama.common.utils.preview_registry import PreviewRegistry
    return PreviewRegistry.get_model(demo.surface or demo.app)


def _kept(demo: Demo, account) -> dict:
    from wama.common.utils.user_settings import get_user_app_setting
    return dict(get_user_app_setting(account, SETTINGS_APP, f'{demo.app}.{demo.id}') or {})


def _holds(card: DemoCard, row) -> bool:
    from wama.common.utils.batch_common import normalized_statuses
    return normalized_statuses([row])[0] == ('SUCCESS' if card.state == DONE else 'PENDING')


def cards_of(demo: Demo) -> dict:
    """`{clé: élément}` — les cards préparées qui tiennent encore leur déclaration et leur état. Une clé absente
    est à (re)préparer."""
    account = demo_account()
    if account is None:
        return {}
    kept, model = _kept(demo, account), _model_of(demo)
    wanted = {c.key: kept.get(c.key) or {} for c in demo.cards}
    rows = {r.pk: r for r in demo_rows_of(model, account)
            .filter(pk__in=[w['pk'] for w in wanted.values() if w.get('pk')])}
    return {c.key: rows[wanted[c.key]['pk']] for c in demo.cards
            if wanted[c.key].get('pk') in rows and wanted[c.key].get('made_of') == _made_of(c)
            and _holds(c, rows[wanted[c.key]['pk']])}


def demo_rows_of(model, account):
    from wama.common.models import owner_field_of
    return model._default_manager.filter(**{owner_field_of(model): account})


def prepare(demo: Demo, timeout_s: int = 180) -> dict:
    """Prépare ce qui manque à `demo` et rend `cards_of` : dépôt par l'outil d'ajout de l'app, traitement par son
    outil de lancement — les gestes d'un utilisateur, sur les vrais workers. Sans rien à refaire, ne touche rien."""
    with _one_at_a_time(timeout_s * len(demo.cards) + 60):
        _prepare_missing(demo, timeout_s)
    ready = cards_of(demo)
    missing = [c.key for c in demo.cards if c.key not in ready]
    if missing:
        raise DemoNotReady(f"cards non tenues après préparation : {', '.join(missing)}")
    return ready


def _prepare_missing(demo: Demo, timeout_s: int) -> None:
    from wama.common.utils.user_settings import save_user_app_settings
    account = demo_account(create=True)
    kept, held = _kept(demo, account), cards_of(demo)
    for card in demo.cards:
        drawn, before = _drawn(card), kept.get(card.key) or {}
        if card.key in held and before.get('drawn') == drawn:
            continue
        _drop_card(_model_of(demo), account, before.get('pk'))

        def note(pk):
            # Dès sa naissance : une card dont le traitement échoue reste connue, donc retirée à la suivante.
            kept[card.key] = {'pk': pk, 'made_of': _made_of(card), 'drawn': drawn}
            save_user_app_settings(account, SETTINGS_APP, {f'{demo.app}.{demo.id}': kept})
        _make(demo, card, account, timeout_s, note)


@contextlib.contextmanager
def _one_at_a_time(longest_s: int):
    """Une seule préparation à la fois, toutes démonstrations confondues : une card née se reconnaît à ce qu'elle
    n'était pas là avant."""
    from django.core.cache import cache
    key, deadline = 'wama:demo_replay:preparing', time.monotonic() + longest_s
    while not cache.add(key, 1, longest_s):
        if time.monotonic() > deadline:
            raise DemoNotReady('une autre préparation est en cours')
        time.sleep(1)
    try:
        yield
    finally:
        cache.delete(key)


def _drop_card(model, account, pk) -> None:
    """La card périmée d'une déclaration changée part, avec ce qu'elle a produit. Son média témoin, que d'autres
    cards désignent, reste."""
    row = demo_rows_of(model, account).filter(pk=pk).first() if pk else None
    if row is not None:
        from wama.common.services.retention import purge_element
        purge_element(row)


def _make(demo: Demo, card: DemoCard, account, timeout_s: int, note) -> None:
    """Fait naître la card, la signale à `note`, puis la mène à l'état déclaré."""
    from wama.common.utils.batch_common import normalized_statuses
    from wama.tool_api import execute_tool, primary_arg_name
    surface = demo.surface or demo.app
    adding = f'add_to_{surface}'
    known = set(demo_rows_of(_model_of(demo), account).values_list('pk', flat=True))
    answer = execute_tool(adding, {primary_arg_name(adding): _placed(card, account), **card.settings}, account)
    born = demo_rows_of(_model_of(demo), account).exclude(pk__in=known).order_by('pk').first()
    if born is None:
        raise DemoNotReady(f"card {card.key} : {answer.get('error') or answer}")
    note(born.pk)
    if card.state == READY:
        return
    launched = execute_tool(f'start_{surface}', {_id_argument(surface): born.pk}, account)
    if launched.get('error'):
        raise DemoNotReady(f"card {card.key} : {launched['error']}")
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        born.refresh_from_db()
        state = normalized_statuses([born])[0]
        if state == 'SUCCESS':
            return
        if state == 'FAILURE':
            raise DemoNotReady(f"card {card.key} : {getattr(born, 'error_message', '') or 'échec du traitement'}")
        time.sleep(0.5)
    raise DemoNotReady(f'card {card.key} : pas finie en {timeout_s} s')


def _id_argument(surface: str) -> str:
    from wama.tool_api import TRIAD_SPECS
    return (TRIAD_SPECS.get(surface) or {}).get('id_kwarg') or 'item_id'


def _witness(card: DemoCard) -> bytes:
    module, _, name = card.media.partition(':')
    return getattr(importlib.import_module(module), name)()


def _drawn(card: DemoCard) -> str:
    """L'empreinte des octets du média témoin."""
    return hashlib.sha256(_witness(card)).hexdigest()[:16]


def _placed(card: DemoCard, account) -> str:
    """Écrit le média témoin dans le dossier temporaire du compte et rend son chemin relatif aux médias. Un dossier
    par contenu : une card DÉSIGNE ce fichier, un nouveau dessin ne doit pas remplacer l'original d'une autre."""
    from pathlib import Path

    from django.conf import settings
    data = _witness(card)
    rel = f'users/{account.pk}/temp/demo_{hashlib.sha256(data).hexdigest()[:16]}/{card.file_name}'
    path = Path(settings.MEDIA_ROOT) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel
