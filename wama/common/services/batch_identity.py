"""IDENTITÉ D'UN LOT — ce que la card mère, le volet, le menu « Ajouter à un lot », le calendrier
et la page des partages disent d'un lot (2026-10-19, demande de Fabien : « seul le numéro identifie
un batch, pas son contenu »).

RIEN N'EST DÉCLARÉ ICI, TOUT SE LIT :
  • l'ENTRÉE de chaque élément — celle que sa fiche Infos montre (`DetailRegistry`, spec
    `source_file` / `source_text` / `source_type`) ; son vrai nom, la provenance
    (`InputProvenance.original_name`) quand l'import l'a gardé (la copie de travail peut porter un
    suffixe) ;
  • l'ORIGINE du lot — son fichier de lot (`batch_file`), sinon le DOSSIER commun des sources que
    la provenance a enregistrées (`InputProvenance.ref`) ;
  • ce qui VARIE — les réglages `chip=True` du schéma de l'élément, lus comme la fiche Infos
    (`spec_schema` + porteur `extra_from_params`) et mis en forme comme les pastilles des cards
    (`card_chips.varying_chips_for_items`) ;
  • le NOM donné à la main (`BatchLabel`, adressé comme `BatchSettings`), qui prime ;
  • le TITRE LU dans le contenu (spec `content_title`, 2026-11-08 — les pages d'une partition
    scannée : « le titre est écrit en haut d'une des pages », Fabien), quel que soit l'élément qui
    le porte, puisque les pages n'arrivent pas forcément dans l'ordre (`content_title`).

LE TITRE, dans cet ordre : le nom donné ; le titre lu ; l'entrée si TOUS les éléments partagent la même (un même
fichier traité par plusieurs modèles) ; le fichier de lot ; le dossier d'origine ; sinon la plage
des entrées (« interview_01 … interview_12 », ou « a + 3 autres »). Le numéro du lot reste affiché
à côté : il identifie, le titre décrit.

⚠ APPELÉ À CHAQUE RENDU DE FILE : deux requêtes par page (noms, provenances), aucune par lot ; un
échec de lecture rend un titre dérivé sans nom ni origine, jamais une page en erreur.
"""
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

#: Au-delà, un texte d'entrée (prompt, texte à dire) s'abrège dans un titre.
TEXT_CHARS = 60

#: Le nombre de valeurs d'un réglage qui varie dites en clair ; au-delà, seulement leur nombre.
VALUES_SHOWN = 3

#: Longueur minimale du début commun de deux noms pour les dire en PLAGE (« a … b »).
RANGE_PREFIX = 4

#: Profondeur de la RACINE de chaque nature de source (`provenance.kind_of`) : un dossier commun
#: qui n'est que cette racine (`users/<u>/temp`, `mounts/<id>`) ne nomme rien.
SOURCE_ROOT_DEPTH = {'temp': 3, 'asset': 3, 'mount': 2}

#: Longueur maximale d'un nom donné à la main (colonne `BatchLabel.label`).
LABEL_MAX = 120


# ── L'entrée d'un élément ────────────────────────────────────────────────────────────────────

def _spec_of(element_model):
    from wama.common.utils.detail_registry import DetailRegistry
    surface = DetailRegistry.surface_of(element_model)
    return surface, ((DetailRegistry.get(surface) or {}).get('spec') or {}) if surface else {}


def _source_field(element, form):
    """Le champ fichier que la spec désigne comme entrée — un nom, ou le premier non vide d'une
    liste (la forme « premier champ non vide » de `spec_value`)."""
    # Un nom désigne un champ ou un PORT (`port_fields.element_value`, la règle de `spec_value`,
    # 2026-11-25) : l'avatar de l'avatarizer est déclaré par ses ports.
    from wama.common.utils.port_fields import element_value
    if isinstance(form, str):
        return form
    if isinstance(form, (list, tuple)):
        return next((n for n in form if element_value(element, n)), None)
    return None


def _file_name(value) -> str:
    name = getattr(value, 'name', None) if not isinstance(value, str) else value
    return Path(str(name)).name if name else ''


def entry_file(element) -> str:
    """Le fichier d'ENTRÉE déclaré d'un élément (`spec.source_file` de sa spec de détail), en
    chemin relatif à `media/` — '' s'il n'en porte pas. Lu par qui doit savoir ce que l'élément
    reçoit, pas seulement comment le nommer : les réglages qu'il tire de son fichier
    (`batch_settings.computed_values`, 2026-11-05)."""
    from wama.common.utils.port_fields import element_value
    _, spec = _spec_of(type(element))
    field = _source_field(element, spec.get('source_file'))
    value = element_value(element, field) if field else None
    name = getattr(value, 'name', None) if not isinstance(value, str) else value
    return str(name or '')


def element_entry(element, origins=None) -> dict:
    """L'entrée DÉCLARÉE d'un élément : `{'name', 'text', 'nature', 'origin'}` (`''` / None quand
    rien n'est déclaré). `origins` : les provenances déjà lues (`_origins_for`)."""
    from wama.common.app_registry import category_of_path
    from wama.common.utils.detail_registry import spec_value
    _, spec = _spec_of(type(element))
    field = _source_field(element, spec.get('source_file'))
    origin = (origins or {}).get((element._meta.app_label, type(element).__name__, element.pk,
                                  field)) if field else None
    from wama.common.utils.port_fields import element_value
    name = (origin.original_name if origin is not None and origin.original_name
            else _file_name(element_value(element, field) if field else None))
    text = ' '.join(str(spec_value(element, spec.get('source_text')) or '').split())
    nature = spec_value(element, spec.get('source_type'))
    if not isinstance(nature, str) or not nature:
        nature = category_of_path(name) if name else ''
    return {'name': name, 'text': text, 'nature': nature, 'origin': origin}


def element_entries(elements) -> list:
    """Les entrées déclarées de `elements`, dans leur ordre — leurs provenances lues en UNE
    requête (`_origins_for`). La lecture publique : `element_entry(e)` seul, sans provenances, rend
    le nom du fichier sur disque, pas le vrai nom."""
    elements = list(elements)
    origins = _origins_for(elements)
    return [element_entry(e, origins) for e in elements]


def read_title(element) -> str:
    """Le titre LU dans le contenu d'un élément (spec `content_title` de sa fiche), ou ''."""
    from wama.common.utils.detail_registry import spec_value
    _, spec = _spec_of(type(element))
    value = spec_value(element, spec.get('content_title')) if spec.get('content_title') else ''
    return ' '.join(str(value or '').split())


def content_title(elements) -> str:
    """Le titre que portent les éléments d'un lot : celui que le plus d'entre eux ont LU (une page
    mal lue ne l'emporte pas), à égalité le premier dans l'ordre des lignes — '' si aucun."""
    titles = [t for t in (read_title(e) for e in elements) if t]
    return max(titles, key=titles.count) if titles else ''


def read_page(element):
    """Le numéro de page LU dans le contenu d'un élément (spec `content_page` de sa fiche), ou None."""
    from wama.common.utils.detail_registry import spec_value
    _, spec = _spec_of(type(element))
    value = spec_value(element, spec.get('content_page')) if spec.get('content_page') else None
    return value if isinstance(value, int) and value > 0 else None


def order_by_read_pages(lot, element_model, current=None) -> bool:
    """Range les éléments du lot par le numéro de page LU (spec `content_page`) — décision de Fabien
    (2026-11-08) : les pages d'une partition déposées dans le désordre se rangent seules. Une page
    sans numéro qui porte le TITRE lu ouvre l'œuvre (page 1) ; celles sans repère suivent, dans
    leur ordre. `current` : l'élément qui vient d'être lu, tel qu'il est en mémoire (ses valeurs ne
    sont pas encore écrites). Rend True si l'ordre a changé — rien ne bouge sans aucun repère."""
    from wama.common.utils.batch_common import batch_elements, set_batch_order
    elements = batch_elements(lot, element_model)
    if current is not None:
        elements = [current if e.pk == current.pk else e for e in elements]

    def place(index, element):
        """(sans repère ?, page, déduite ?, rang) — un numéro LU passe avant la page 1 déduite
        du titre, à égalité de page."""
        number = read_page(element)
        if number:
            return (False, number, False, index)
        if read_title(element):
            return (False, 1, True, index)
        return (True, 0, False, index)
    places = [(place(index, e), e) for index, e in enumerate(elements)]
    if all(p[0] for p, _ in places):
        return False
    ordered = [e.pk for _, e in sorted(places, key=lambda t: t[0])]
    if ordered == [e.pk for e in elements]:
        return False
    set_batch_order(lot, element_model, ordered)
    return True


def entry_label(entry) -> str:
    """Ce qu'on DIT d'une entrée : son texte (le prompt, le texte à dire) s'il y en a un — c'est
    lui que l'utilisateur a écrit, le fichier qui l'accompagne (image de référence, voix) est
    secondaire —, sinon le nom du fichier."""
    text = entry.get('text') or ''
    if text:
        return text if len(text) <= TEXT_CHARS else text[:TEXT_CHARS - 1].rstrip() + '…'
    return entry.get('name') or ''


# ── Lectures groupées (une requête chacune, quelle que soit la page) ─────────────────────────

def _key(batch):
    from wama.common.services.batch_settings import address
    a = address(batch)
    return (a['app'], a['batch_type'], a['batch_id'])


def _labels_for(batches) -> dict:
    from django.db.models import Q
    from wama.common.models import BatchLabel
    groups = {}
    for b in batches:
        app, kind, pk = _key(b)
        groups.setdefault((app, kind), []).append(pk)
    if not groups:
        return {}
    q = Q()
    for (app, kind), ids in groups.items():
        q |= Q(app=app, batch_type=kind, batch_id__in=ids)
    try:
        return {(r.app, r.batch_type, r.batch_id): r.label for r in BatchLabel.objects.filter(q)}
    except Exception:
        logger.warning('[batch_identity] noms de lot illisibles', exc_info=True)
        return {}


def _origins_for(elements) -> dict:
    from django.db.models import Q
    from wama.common.models import InputProvenance
    groups = {}
    for e in elements:
        groups.setdefault((e._meta.app_label, type(e).__name__), []).append(e.pk)
    if not groups:
        return {}
    q = Q()
    for (app, kind), ids in groups.items():
        q |= Q(app=app, object_type=kind, object_id__in=ids)
    try:
        return {(p.app, p.object_type, p.object_id, p.field): p
                for p in InputProvenance.objects.filter(q)}
    except Exception:
        logger.warning('[batch_identity] provenances illisibles', exc_info=True)
        return {}


# ── Ce que le titre et ses détails disent ────────────────────────────────────────────────────

def _distinct(values):
    out = []
    for v in values:
        if v and v not in out:
            out.append(v)
    return out


def _folder_of(entries):
    """Le dossier d'où viennent TOUS les éléments (leur provenance), ou ''. Un élément sans
    provenance, une source qui n'est pas un dossier (la sortie d'une autre card), ou des dossiers
    différents : pas d'origine commune à dire."""
    from wama.common.utils.provenance import kind_of
    parents = set()
    for e in entries:
        origin = e.get('origin')
        ref = getattr(origin, 'ref', '') if origin is not None else ''
        depth = SOURCE_ROOT_DEPTH.get(kind_of(ref)) if ref else None
        parent = Path(ref).parent if ref else None
        if depth is None or parent is None or len(parent.parts) <= depth:
            return ''
        parents.add(parent.as_posix())
    return Path(parents.pop()).name if len(parents) == 1 else ''


def _range(labels, count, noun) -> str:
    """Plusieurs entrées distinctes : leur DÉBUT COMMUN (« Bonneuil_plateforme_… ») — des noms qui
    ne diffèrent qu'à la fin se lisent mieux ainsi que bout à bout —, sinon la première et le
    compte des autres (« un chat roux… + 1 autre »). Le nombre d'entrées n'est dit que s'il
    diffère du nombre de cards (`count`), que l'en-tête affiche déjà : « (2 fichiers) »."""
    if len(labels) == 1:
        return labels[0]
    import os
    common = os.path.commonprefix(labels)
    if len(common) >= RANGE_PREFIX:
        return f'{common}…' + (f' ({len(labels)} {noun})' if len(labels) != count else '')
    others = len(labels) - 1
    return f"{labels[0]} + {others} autre{'s' if others > 1 else ''}"


def _varying(works) -> list:
    """« Modèle : whisper, voxtral » pour chaque réglage `chip=True` qui diffère."""
    from wama.common.utils.card_chips import varying_chips_for_items
    from wama.common.utils.detail_registry import spec_schema
    surface, spec = _spec_of(type(works[0]))
    if not surface:
        return []
    schema = [p if isinstance(p, dict) else p.to_dict()
              for p in (spec_schema(works[0], spec, surface) or [])]
    carrier = spec.get('extra_from_params')
    values_of = ((lambda w: getattr(w, carrier, None) or {}) if isinstance(carrier, str) else None)
    out = []
    for v in varying_chips_for_items(works, schema, values_of):
        shown = v['values']
        out.append(f"{v['title']} : {', '.join(shown)}" if len(shown) <= VALUES_SHOWN
                   else f"{v['title']} ({len(shown)} valeurs)")
    return out


def _natures(entries) -> str:
    """« 8 audio · 4 vidéos » quand le lot MÊLE des natures (une seule : le total la dit déjà)."""
    from wama.common.app_registry import MEDIA_CATEGORY_LABELS
    counts = {}
    for e in entries:
        if e.get('nature'):
            counts[e['nature']] = counts.get(e['nature'], 0) + 1
    if len(counts) < 2:
        return ''
    return ' · '.join(f"{n} {MEDIA_CATEGORY_LABELS.get(k, k).lower()}" for k, n in counts.items())


def _identity(batch, works, name, origins) -> dict:
    entries = [element_entry(w, origins) for w in works]
    labels = _distinct(entry_label(e) for e in entries)
    batch_file = _file_name(getattr(batch, 'batch_file', None))
    details = []
    read = content_title(works)
    if name:
        title, kind = name, 'manual'
    elif read:
        title, kind = read, 'content'
    elif len(works) > 1 and len(labels) == 1 and all(entry_label(e) for e in entries):
        title, kind = labels[0], 'shared_input'
    elif batch_file:
        title, kind = batch_file, 'batch_file'
    else:
        folder = _folder_of(entries) if entries else ''
        if folder:
            title, kind = folder, 'folder'
        elif labels:
            noun = 'textes' if any(e.get('text') for e in entries) else 'fichiers'
            title, kind = _range(labels, len(works), noun), 'inputs'
        else:
            title, kind = '', ''
    if works:
        try:
            details.extend(_varying(works))
        except Exception:
            logger.warning('[batch_identity] réglages du lot illisibles', exc_info=True)
    natures = _natures(entries) if kind != 'shared_input' else ''
    if natures:
        details.append(natures)
    return {'title': title, 'kind': kind, 'manual': name or '', 'details': details,
            'number': batch.pk}


# ── Lectures publiques ───────────────────────────────────────────────────────────────────────

def identify(pairs) -> list:
    """L'identité de chaque lot de `pairs` — `[(lot, [éléments]), …]`, éléments dans l'ordre des
    lignes (`batch_elements`, ou le cache de `build_batches_list`). Lots de modèles différents
    admis (le calendrier mêle les apps). Deux requêtes en tout."""
    pairs = [(b, list(ws or [])) for b, ws in pairs]
    names = _labels_for([b for b, _ in pairs])
    origins = _origins_for([w for _, ws in pairs for w in ws])
    return [_identity(b, ws, names.get(_key(b)), origins) for b, ws in pairs]


def identity_of(batch) -> dict:
    """L'identité d'UN lot, ses éléments lus par `batch_elements` (pour qui ne tient que le lot)."""
    from wama.common.utils.batch_common import batch_elements, surface_for_batch_model
    from wama.common.utils.preview_registry import PreviewRegistry
    surface = surface_for_batch_model(type(batch))
    elements = batch_elements(batch, PreviewRegistry.get_model(surface)) if surface else []
    return identify([(batch, elements)])[0]


def display_title(identity) -> str:
    """Le titre à afficher : le titre de l'identité, sinon le numéro (« Lot #12 »)."""
    return identity.get('title') or f"Lot #{identity.get('number')}"


def label_of(batch) -> str:
    """Le nom donné à la main à ce lot, ou ''."""
    return _labels_for([batch]).get(_key(batch), '')


def rename(batch, label: str) -> str:
    """Donne (ou efface, `label` vide) le nom d'un lot. Rend le nom retenu ('' = effacé)."""
    from wama.common.models import BatchLabel
    app, kind, pk = _key(batch)
    label = ' '.join(str(label or '').split())[:LABEL_MAX]
    if not label:
        BatchLabel.objects.filter(app=app, batch_type=kind, batch_id=pk).delete()
        return ''
    BatchLabel.objects.update_or_create(app=app, batch_type=kind, batch_id=pk,
                                        defaults={'label': label})
    return label


def forget(batch) -> int:
    """Le nom part avec le lot (appelé par la suppression du lot, comme `batch_settings.forget`)."""
    from wama.common.models import BatchLabel
    app, kind, pk = _key(batch)
    return BatchLabel.objects.filter(app=app, batch_type=kind, batch_id=pk).delete()[0]


# ── Le PIED d'un lot rangé sous sa card source ───────────────────────────────────────────────

#: Au-delà, un point par card ne se lit plus : un seul, l'état commun.
FOOT_DOTS = 8
#: Les extraits ou les pistes que nomme le pied ; au-delà, les premiers et le compte du reste.
FOOT_NAMES = 6
#: Les moteurs nommés après le meilleur ; les suivants se comptent.
FOOT_OTHERS = 2


def foot_of(row) -> dict:
    """Ce que DIT le pied d'un lot rangé sous sa card source (`_batch_foot.html`, `CARD_DESIGN §11`, accord de
    Fabien du 2026-12-29), ou `{}` pour un lot qui n'est rangé sous aucune card : ce que sont ses cards
    (`one`, `many`, `noun` : variations, extraits, ou le nom que le modèle donne à ses parties), ce qui
    y varie (`details`) ou — mesuré sur les mêmes références — sa conclusion (`best`, `others`, `more`, au taux `rate`), et
    l'état de ses cards ACTIVES (`done` sur `active` : `count`, `ratio` ;
    `dots`, `running`, `failed`). Aucune requête : `row` porte ce que la file a lu
    (`batch_common.build_batches_list`, cards désactivées comprises : `inactive`)."""
    from wama.common.models import normalize_job_status
    from wama.common.services.process_runs import OPEN_STATES, batch_step_status
    from wama.common.utils.derived_cards import SEGMENT, VARIATION, common_kind
    if not (row or {}).get('derived_of'):
        return {}
    cards = [e for e in (getattr(it, 'elem', it) for it in row.get('items') or ()) if e is not None]
    kind = common_kind(cards)
    one, many = {VARIATION: ('variation', 'variations'), SEGMENT: ('extrait', 'extraits'),
                 '': ('card', 'cards')}.get(kind) or getattr(cards[0], 'PART_NOUNS', ('partie', 'parties'))
    off = row.get('inactive') or ()
    states = [normalize_job_status(getattr(e, 'shown_state', None) or getattr(e, 'status', ''))
              for e in cards if str(getattr(e, 'pk', '')) not in off]
    identity = row.get('identity') or {}
    if kind == VARIATION or not kind:
        details = list(identity.get('details') or ())
    else:                                                 # des extraits, des pistes : chacune par son nom
        names = [str(getattr(e, 'derived_label', '') or '') for e in cards]
        names = [n.removeprefix('Extrait').lstrip(' ,') for n in names if n]
        shown = names if len(names) <= FOOT_NAMES else names[:FOOT_NAMES - 1]
        details = [', '.join(shown) + (f' et {len(names) - len(shown)} de plus' if len(names) > len(shown) else '')
                   ] if names else []
    out = {'kind': kind, 'one': one, 'many': many, 'noun': one if len(cards) == 1 else many, 'details': details,
           'active': len(states), 'done': states.count('SUCCESS'), 'failed': states.count('FAILURE'),
           'running': sum(1 for state in states if state in OPEN_STATES),
           'count': f"{states.count('SUCCESS')} sur {len(states)}" if states else 'aucune active',
           'ratio': f"{states.count('SUCCESS')}/{len(states)}" if states else '–',
           'dots': states if len(states) <= FOOT_DOTS else [batch_step_status(states)]}
    measured = row.get('evaluation') or {}
    # Le taux que l'évaluation met EN TÊTE (`batch_evaluation` : `front`, `shown`) — jamais choisi ici : le pied et
    # la ligne « Évaluation » dépliée dessous disent le même chiffre.
    ranked = []
    for m in measured.get('models') or ():
        told = next((r['percent'] for r in m.get('shown') or () if r['fidelity'] == measured.get('front')),
                    m.get('primary_percent'))
        if told is not None:
            ranked.append({'label': m['model_label'], 'percent': told})
    if measured.get('comparable') and len(ranked) > 1:
        rest = ranked[1:]
        out.update(best=ranked[0], others=rest[:FOOT_OTHERS], more=len(rest[FOOT_OTHERS:]),
                   rate=measured.get('front_label') or measured.get('primary_label') or '')
    return out
