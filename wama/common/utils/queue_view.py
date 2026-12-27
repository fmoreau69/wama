"""
WAMA — Tri + filtrage COMMUNS de la file unifiée (batches_list).

Extrait du pilote Transcriber (2026-06-29) pour héritage par toutes les apps.
Persisté en session (clés PARTAGÉES entre apps : la préférence de tri/filtre est
globale à WAMA — homogénéité UX, on retrouve le même ordre d'une app à l'autre).

Contrat d'entrée (structure batch unifiée transcriber/composer/synthesizer) :
    entry = {
        'obj': batch,            # .id, .total, .created_at
        'items': [...],
        'success_count': int,    # requis par le filtre
        'running_count': int,
        'failure_count': int,
        ...                      # champs propres à l'app, ignorés ici
    }

Usage (vue index) :
    from wama.common.utils.queue_view import apply_queue_sort_filter
    batches_list, q_sort, q_filter = apply_queue_sort_filter(
        request, batches_list, name_of=_name)   # _name(entry) -> str (tri 'name')
    # → passer q_sort / q_filter au template et inclure common/_queue_toolbar.html
"""


def _total(entry):
    return entry['obj'].total if entry['obj'] is not None else len(entry['items'])


#: Les statuts qu'on peut CUMULER dans la barre (choix multiple, demande de Fabien du 2026-12-20) :
#: valeur → l'entrée le porte-t-elle ? Un lot en porte plusieurs. Les cases du menu
#: (`toolbar/_statut.html`) sont confrontées à ces clés par `tests_queue_sort`.
#: `awaiting` et `stale` sont À PART : chacun appelle son geste (attendre ou baisser la qualité ;
#: relancer), et se perdait dans « Brouillon » ou « Terminé ». `.get()` : une entrée construite hors
#: de la brique commune (compteur absent) ne fait pas tomber la file.
STATUS_FILTERS = {
    'draft': lambda b: (b['success_count'] + b['running_count'] + b['failure_count']) < _total(b),
    'awaiting': lambda b: b.get('awaiting_count', 0) > 0,
    'running': lambda b: b['running_count'] > 0,
    'success': lambda b: b['success_count'] > 0,
    'failure': lambda b: b['failure_count'] > 0,
    'stale': lambda b: b.get('stale_count', 0) > 0,
}


def chosen_statuses(value) -> str:
    """Les statuts CONNUS de `value` (« running,failure »), ou 'all' : aucun, tous, ou rien de connu.
    La valeur vient de l'adresse et retourne dans la page : rien d'inconnu n'en ressort."""
    asked = str(value or '').split(',')
    kept = [key for key in STATUS_FILTERS if key in asked]
    return ','.join(kept) if 0 < len(kept) < len(STATUS_FILTERS) else 'all'


#: Les cards que la page rend ENTIÈRES (2026-12-25, accord de Fabien : « chargement progressif des
#: cards ») : les premières qu'on voit. Une file plus courte n'est jamais différée.
WHOLE_CARDS = 12


def _shown_and_folded(entries):
    """Les lignes de card d'une file : celles que la page MONTRE à l'ouverture (les cards seules, dans
    l'ordre), puis celles des lots, REPLIÉS — lots dérivés compris, à toute profondeur."""
    shown, folded = [], []

    def walk(entry, top):
        obj = entry.get('obj')
        alone = obj is None or getattr(obj, 'is_unitary', False)
        for item in entry.get('items') or ():
            (shown if top and alone else folded).append(item)
            for lot in getattr(item, 'derived_lots', None) or ():
                walk(lot, False)
    for entry in entries:
        walk(entry, True)
    return shown, folded


def defer_cards(entries, whole=WHOLE_CARDS):
    """CHARGEMENT PROGRESSIF (2026-12-25) — dit quelles cards d'une longue file partent en COQUILLE :
    `item.card_shell`, que `_queue_entry.html` rend par `_card_shell.html` ; la file les complète
    d'elle-même après l'affichage (`wama-queue.js`, par la route `card_html` de l'app). Mesuré avant :
    3,6 s pour les 88 cards du composer, dont 63 dans des lots repliés que personne ne voyait.

    La coquille garde la RACINE de sa card — son numéro, son état, son aperçu — à sa place : ordre,
    comptes, sélection, classeurs et glisser ne changent pas. Partent toujours entières : les `whole`
    premières, et une card EN COURS (les apps démarrent leur suivi au chargement de la page)."""
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.detail_registry import DetailRegistry
    shown, folded = _shown_and_folded(entries)
    surfaces = {}
    for item in (shown + folded)[whole:]:
        elem = getattr(item, 'elem', None)
        states = {getattr(elem, 'status', ''), getattr(elem, 'shown_state', '')}
        if elem is None or states & set(OPEN_STATES):
            continue
        model = type(elem)
        if model not in surfaces:
            surfaces[model] = DetailRegistry.surface_of(model)
        address = DetailRegistry.preview_url(surfaces[model], elem.pk) if surfaces[model] else ''
        if address:                 # sans aperçu commun, la racine ne se dit pas : card entière
            item.card_shell = {'preview_url': address}
    return entries


def apply_queue_sort_filter(request, batches_list, *, name_of):
    """Applique le tri + filtrage de file (persistés en session) et renvoie
    (batches_list, q_sort, q_filter). `name_of(entry)` fournit la clé du tri 'name'
    (spécifique app : nom de fichier, prompt…). `q_filter` : 'all' ou des statuts cumulés
    (`STATUS_FILTERS`), séparés par une virgule."""
    # Une démonstration montre toutes ses cards : le filtre gardé en session est celui du compte.
    from wama.common.services.demo_replay import is_replaying
    if is_replaying():
        return batches_list, 'recent', 'all'
    # Défaut = CHRONOLOGIQUE récent (plus de « batchs d'abord » — décision 2026-06-29).
    q_sort = request.GET.get('sort') or request.session.get('q_sort') or 'recent'
    q_filter = chosen_statuses(request.GET.get('filter') or request.session.get('q_filter'))
    # Une entrée SANS LOT (`obj` à None) se trie sur sa card (2026-10-02). Cas mesuré : une card
    # REÇUE du converter que son propriétaire n'a pas encore rangée dans un lot (le rangement est
    # paresseux, à SA visite) — chez le destinataire, cette seule card faisait tomber toute la
    # file en 500. Même principe que les `.get()` et `getattr` plus bas.
    def _anchor(b):
        return b['obj'] if b['obj'] is not None else b['items'][0]

    if q_filter != 'all':
        wanted = [STATUS_FILTERS[key] for key in q_filter.split(',')]
        batches_list = [b for b in batches_list if any(carries(b) for carries in wanted)]

    _sorters = {
        'recent': (lambda b: _anchor(b).created_at, True),
        'oldest': (lambda b: _anchor(b).created_at, False),
        'name':   (name_of, False),
        # Groupé : type d'abord (batch vs card unique), chronologie récente en 2nd ordre.
        'batches_first': (lambda b: (0 if _total(b) > 1 else 1, -_anchor(b).created_at.timestamp()), False),
        'singles_first': (lambda b: (0 if _total(b) == 1 else 1, -_anchor(b).created_at.timestamp()), False),
        # MANUEL — l'ordre que l'utilisateur a posé au drag (CARD_DESIGN §3bis). C'est le seul
        # tri qui LIT une colonne au lieu de la calculer : `QueueOrderMixin.queue_index`.
        #
        # `queue_index == 0` veut dire « jamais ordonné à la main » et passe EN TÊTE, par récence
        # — donc une file jamais manipulée s'affiche exactement comme en tri `recent`, et un
        # import arrivé après un classement manuel apparaît en haut plutôt qu'au milieu d'un
        # ordre qu'il n'a pas connu. `reorder_queue` écrit 1..N, jamais 0.
        #
        # ⚠ `getattr` et non `b['obj'].queue_index` : ce tri doit rester sûr pour une file
        # construite hors du contrat commun (monde Data, page de démo), sinon choisir « Manuel »
        # une fois ferait tomber la file en 500 dans TOUTE app dont le batch n'a pas le mixin —
        # et le tri est persisté en SESSION, donc l'erreur suivrait l'utilisateur d'app en app.
        # Une entrée REÇUE porte l'ordre de SON destinataire (`b['queue_index']`, 2026-10-02) :
        # celui du lot est l'ordre de son propriétaire, qu'un autre ne doit ni lire ni écrire.
        'manual': (lambda b: (b['queue_index'] if 'queue_index' in b
                              else getattr(b['obj'], 'queue_index', 0) or 0,
                              -_anchor(b).created_at.timestamp()), False),
    }
    # Un tri inconnu (l'adresse) vaut `recent` et se RENVOIE `recent` : la barre montre ce qui agit.
    if q_sort not in _sorters:
        q_sort = 'recent'
    request.session['q_sort'] = q_sort
    request.session['q_filter'] = q_filter
    _key, _rev = _sorters[q_sort]
    batches_list.sort(key=_key, reverse=_rev)
    # Dernier geste commun des dix files (et des pages générées) avant le rendu : l'ordre est connu.
    # `?cards=all` rend la page entière d'un coup, `?cards=<n>` n'en rend que n (mesure, comparaison,
    # scénario nocturne : le compte de test n'a pas toujours une longue file).
    asked = request.GET.get('cards', '')
    if asked != 'all':
        defer_cards(batches_list, int(asked) if asked.isdecimal() else WHOLE_CARDS)
    return batches_list, q_sort, q_filter
