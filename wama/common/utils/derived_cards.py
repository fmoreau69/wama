"""CARDS DÉRIVÉES — les résultats d'une card deviennent des cards, rangées sous elle.

Demande de Fabien (2026-11-12) : « après avoir ajouté un audio en entrée qui devient une card
unitaire, pouvoir découper l'audio en stems et que ça devienne un lot contenant les stems séparés
de l'audio, pour pouvoir par exemple déchiffrer la partition d'un élément séparé ». Décision du
même jour : la card DEVENAIT le lot — l'originale en tête, ses pistes à la suite. Décision du
2026-11-19, livrée le 23 (`family_lot`, `MODES_QUEUE_UX §5quater`) : un morceau seul reste une card
seule ; ses pistes, une card par piste, chacune avec ses réglages, vont dans un lot À ELLES que la
file montre sous lui.

Le geste est générique (une app qui découpe une vidéo en plans, un document en pages, y
viendrait) ; il n'existait nulle part (relevé le 2026-11-12 : aucune brique « une card → N
cards ») et se compose des briques et déclarations existantes — l'app n'y repasse RIEN de ce
qu'elle a déjà déclaré :
  • une card dérivée est une COPIE de la source : la remise à zéro et les sorties vidées sont
    celles du geste ⧉ (`reset_on_duplicate`, `output_fields`), la liaison de lot celle de sa
    fabrique — lues à la déclaration d'élément de l'app (`batch_views.element_declaration`,
    revérification du 2026-11-13 : la 1ʳᵉ version se les faisait repasser par la glu, une jumelle
    les aurait reçus de l'original) ; `duplicate_instance` vide déjà ce que ses process ont écrit ;
  • elle n'hérite d'AUCUNE ligne de lot : la règle de nommage de sa ligne (`item_extra(copie,
    original)`) reçoit la card elle-même comme origine — elle se nomme d'après SON entrée ;
  • le LOT qui les reçoit (`family_lot`) et le rattachement à la suite (`attach_to_batch`) ;
  • le LIEN card → card du mixin commun (`DerivedCardMixin` : `derived_from`, `derived_role`),
    qui fait l'IDENTITÉ d'une card dérivée — relancer le process de la source REMPLACE l'entrée
    des cards existantes (l'ancien fichier part par `safe_delete_file`, le geste d'une relance),
    elle n'en crée pas d'autres ;
  • la PROVENANCE du fichier (`provenance.record_provenance`, kind `app`) : d'où vient l'entrée.

Une card dérivée que l'utilisateur a déplacée reste où il l'a mise (seule son entrée est
remplacée). Une card dérivée ne se lance pas toute seule : l'utilisateur choisit ce qu'il fait de
chaque piste.
"""
import logging
import os

logger = logging.getLogger(__name__)



#: Au-delà, ce n'est plus une lignée de cards : une piste d'une piste d'une piste… s'arrête bien
#: avant (une séparation donne UN étage ; deux ou trois en enchaînant les gestes).
ORIGIN_DEPTH = 16

#: Le rôle d'une card EXTRAITE d'un segment (2026-12-10, `ROUTE §10.7.14 ⑳`,
#: `media_marks.extract_segments`) : ses bornes sur l'axe du fichier, qui font son IDENTITÉ —
#: extraire deux fois le même segment rend la même card.
SEGMENT_ROLE = 'segment:'


#: Le rôle d'une card extraite de PLUSIEURS segments (2026-12-14) : leur nombre, leur étendue et
#: l'empreinte de leurs bornes — le rôle tient dans son champ (64 caractères) quel que soit leur
#: nombre, et les mêmes segments rendent la même card.
SEGMENTS_ROLE = 'segments:'


#: Le rôle d'une VARIATION (2026-12-21, `WAMA_QUALITE §10.12.1`, décision de Fabien : « Ok pour le
#: rôle variation: ») : une card du plan d'essais de sa source — la MÊME entrée traitée par un autre
#: modèle (puis, s'il y en a, d'autres valeurs de réglage). Ses valeurs font son IDENTITÉ : relancer
#: la source réutilise les mêmes cards. `derived_relation` (un champ) a été abandonné le 2026-12-09 :
#: la sorte d'une card dérivée se lit sur son rôle, comme celle d'un extrait (`role_kind`).
VARIATION_ROLE = 'variation:'

#: Les SORTES de cards dérivées, lues sur leur rôle (`role_kind`) — une seule lecture pour toutes.
SEGMENT, VARIATION, PART = 'segment', 'variation', 'part'

#: Longueur du rôle (colonne `DerivedCardMixin.derived_role`).
ROLE_MAX = 64

#: Ce qu'un rôle ne porte jamais : les séparateurs d'une liste TAPÉE de parties (`part_names`).
_ROLE_FORBIDDEN = (',', ';', '\n', '\r')


def role_kind(role) -> str:
    """La SORTE d'une card dérivée, lue sur son rôle : `SEGMENT` (extraite d'un ou plusieurs
    segments), `VARIATION` (une card du plan d'essais de sa source), `PART` (une partie produite par
    un process de la source — une piste séparée) ; '' pour une card qui ne dérive de rien."""
    role = str(role or '')
    if not role:
        return ''
    if role.startswith((SEGMENT_ROLE, SEGMENTS_ROLE)):
        return SEGMENT
    if role.startswith(VARIATION_ROLE):
        return VARIATION
    return PART


def variation_role(model_key: str = '', settings=None) -> str:
    """Le rôle d'une variation : `variation:<clé du modèle>`, puis `&<réglage>=<valeur>` pour chaque
    autre réglage qui la distingue (dans l'ordre donné). Les mêmes valeurs rendent le même rôle ;
    au-delà de `ROLE_MAX`, le début reste lisible et une empreinte des valeurs garde l'identité. Un
    séparateur de liste tapée (`,` `;` retour à la ligne) devient une espace."""
    import hashlib
    said = str(model_key or '') + ''.join(f'&{name}={value}' for name, value in (settings or ()))
    for sep in _ROLE_FORBIDDEN:
        said = said.replace(sep, ' ')
    role = f'{VARIATION_ROLE}{said}'
    if len(role) <= ROLE_MAX:
        return role
    digest = hashlib.sha1(said.encode('utf-8')).hexdigest()[:8]
    return f'{role[:ROLE_MAX - len(digest) - 1]}~{digest}'


def segment_role(start: float, end: float) -> str:
    """Le rôle d'une card extraite du segment `[start, end]` (au millième de seconde)."""
    return f"{SEGMENT_ROLE}{float(start):.3f}-{float(end):.3f}"


def segments_role(spans) -> str:
    """Le rôle d'une card extraite des segments `spans` (`[[début, fin], …]`, dans l'ordre) : celui
    d'UN segment quand il est seul (`segment_role`), sinon `segments:<n>:<début>-<fin>:<empreinte>`."""
    import hashlib
    spans = [(float(low), float(high)) for low, high in spans]
    if len(spans) == 1:
        return segment_role(*spans[0])
    said = ';'.join(f'{low:.3f}-{high:.3f}' for low, high in spans)
    digest = hashlib.sha1(said.encode('ascii')).hexdigest()[:8]
    return (f"{SEGMENTS_ROLE}{len(spans)}:{min(low for low, _ in spans):.3f}-"
            f"{max(high for _, high in spans):.3f}:{digest}")


def role_label(role: str) -> str:
    """Ce que DIT un rôle de card dérivée : « Extrait 0:12 – 0:30 » pour un segment extrait,
    « Extrait, 3 segments 0:12 – 1:40 » pour plusieurs, le rôle tel quel sinon
    (`DerivedCardMixin.derived_label`, qu'une app traduit dans son vocabulaire)."""
    from wama.common.utils.durations import format_clock
    role = str(role or '')
    if role.startswith(SEGMENT_ROLE):
        try:
            start, end = (float(part) for part in role[len(SEGMENT_ROLE):].split('-', 1))
        except ValueError:
            return role
        return f"Extrait {format_clock(start)} – {format_clock(end)}"
    if role.startswith(SEGMENTS_ROLE):
        try:
            count, bounds, _digest = role[len(SEGMENTS_ROLE):].split(':', 2)
            start, end = (float(part) for part in bounds.split('-', 1))
            count = int(count)
        except ValueError:
            return role
        return f"Extrait, {count} segments {format_clock(start)} – {format_clock(end)}"
    if role.startswith(VARIATION_ROLE):
        # Le modèle par son nom court (celui des pastilles et du plan du lot), puis ses réglages.
        model_key, _amp, rest = role[len(VARIATION_ROLE):].partition('&')
        try:
            from wama.common.app_about import short_name
            model = short_name(model_key) if model_key else ''
        except Exception:
            model = model_key
        shown = ' · '.join(part for part in (model, rest.replace('&', ' · ')) if part)
        return shown or role
    return role


def part_names(text) -> list:
    """Les NOMS d'une liste TAPÉE de parties (« Batterie, voix ») : séparés par une virgule, un
    point-virgule ou un retour à la ligne, espaces resserrés, dans l'ordre, tels que tapés (la casse
    se juge à la comparaison). LA découpe d'une telle liste (2026-12-02) : le vocabulaire des
    instruments la lit pour les pistes à extraire (`midi_score.instrument_keys`), l'état des cards
    dérivées et la refusion pour les parties laissées de côté (`names_part`)."""
    import re
    names = []
    for raw in re.split(r'[,;\n]+', str(text or '')):
        name = ' '.join(raw.split())
        if name:
            names.append(name)
    return names


def names_part(name, role, label='') -> bool:
    """Ce nom tapé désigne-t-il cette partie ? Il égale son RÔLE (`derived_role`, la clé que le
    process lui a donnée) ou son LIBELLÉ (`derived_label`, ce que sa card affiche), sans tenir
    compte de la casse. UNE règle (2026-12-02) pour l'état d'une card dérivée (`card_activity`) et
    pour ce qu'un process qui compose laisse de côté (la refusion du composer) : les deux lisent le
    même réglage, ils ne peuvent pas le comprendre différemment."""
    wanted = str(name or '').casefold()
    return bool(wanted) and wanted in {str(role or '').casefold(), str(label or '').casefold()}


def origin_of(card):
    """La card d'ORIGINE d'une card dérivée — sa source, remontée jusqu'à celle qui n'en a pas ;
    la card elle-même sinon. Une piste séparée tient le TEMPS de son mélange, à l'échantillon près
    (2026-11-15) : ce qui se mesure sur le morceau entier (sa pulsation) se lit sur l'origine — une
    voix seule n'a pas de batterie, sa grille de temps flottait de 86 à 96 bpm sur « Plus d'eau »
    quand le mélange tient 90,1 à 0,09 s près. Une chaîne qui boucle s'arrête où elle repasse, et
    la remontée est BORNÉE (`ORIGIN_DEPTH`) : le 2026-11-16, un faux objet de test qui fabriquait
    une source neuve à chaque accès l'a fait tourner jusqu'à 42 Go (suite tuée sans verdict)."""
    seen = set()
    while (getattr(card, 'derived_from_id', None) and card.pk not in seen
           and len(seen) < ORIGIN_DEPTH):
        seen.add(card.pk)
        source = card.derived_from
        if source is None:
            break
        card = source
    return card

def family_lot(source, derived):
    """Le lot qui reçoit une card dérivée NEUVE de `source` — `derived` : ses cards dérivées déjà
    nées. None : il n'existe pas encore, la première l'ouvre (`derive_cards`).

    Décision de Fabien du 2026-11-19, option B soumise au concile : « un morceau seul n'est plus
    mis d'office dans un lot ; ses pistes s'affichent sous la card source ». L'audit demandé par le
    concile (« ce qui suppose qu'une card dérivée est toujours dans un lot ») a répondu : TOUTE
    card est dans un lot (`auto_wrap_orphans` — une card seule est un lot d'un), et une piste hors
    lot aurait été enveloppée seule au premier affichage. Les cards dérivées ont donc LEUR lot, que
    la file montre sous la card source (`batch_common.nest_derived_lots`) : la source reste une card
    seule, et les gestes du lot (▶, ⚙, ↓ réaligner, ZIP, étapes) portent sur les pistes et sur
    elles seules, sans une ligne de plus. Dans l'ordre :
      1. où sont déjà ses sœurs — une famille garde UNE place (y compris les familles nées avant
         cette décision, rangées avec leur source) ;
      2. sinon leur propre lot — None tant qu'il n'existe pas.

    Que la source soit seule ou la fille d'un lot composé par l'utilisateur ne change plus rien
    (2026-11-24) : ses pistes ont leur lot, rangé sous ELLE dans le lot (`nest_derived_lots` range
    sous toute card montrée). Jusque-là elles rejoignaient le lot de leur source, à plat parmi ses
    autres filles — et les gestes de ce lot (▶, ZIP, compte) portaient sur des cards que
    l'utilisateur n'y avait pas mises. C'est la même règle à toute profondeur : une card dérivée
    qui a ses propres dérivées les porte de la même façon."""
    from wama.common.utils.batch_common import batch_of
    for card in derived:
        lot = batch_of(card)
        if lot is not None:
            return lot
    return None


def family_in_one_lot(lot, model):
    """`(source, [cards dérivées])` quand `lot` est une famille rangée ENSEMBLE — une seule card
    qui ne dérive de rien, et des cards qui dérivent toutes d'elle : la forme d'avant le
    2026-11-23, où « la card devenait le lot ». `(None, [])` pour tout autre lot (un lot que
    l'utilisateur a composé, une source sans piste)."""
    from wama.common.utils.batch_common import batch_elements
    members = list(batch_elements(lot, model))
    roots = [m for m in members if not getattr(m, 'derived_from_id', None)]
    derived = [m for m in members if getattr(m, 'derived_from_id', None)]
    if len(roots) != 1 or not derived or any(d.derived_from_id != roots[0].pk for d in derived):
        return None, []
    return roots[0], derived


def split_family(lot, model) -> int:
    """Donne LEUR lot aux cards dérivées d'une famille rangée ensemble (`family_in_one_lot`) : la
    source redevient une card seule, ses pistes passent dans un lot à elles, que la file montre
    sous elle — la forme que `derive_cards` donne aux familles nouvelles. Les lignes sont DÉPLACÉES
    (leurs champs, leur nom de sortie et leur ordre suivent), rien n'est copié ni recréé. Rend le
    nombre de cards déplacées, 0 quand `lot` n'est pas une telle famille. Geste de la commande
    `split_family_lots` (les familles nées avant le 2026-11-23) — sans lui, elles restent des lots
    comme avant, ce qui marche aussi."""
    from django.db import transaction

    from wama.common.utils.batch_views import element_declaration
    source, derived = family_in_one_lot(lot, model)
    if source is None:
        return 0
    from wama.common.utils.batch_common import open_lot
    declared = element_declaration(model) or {}
    with transaction.atomic():
        own = open_lot(type(lot), lot.user, like=lot, batch_extra=declared.get('batch_extra'),
                       total=len(derived))
        for index, card in enumerate(derived):
            line = getattr(card, 'batch_link', None)
            if line is None or line is card:                # FK DIRECTE : l'élément porte son lot
                card.batch = own
                card.batch_row_index = index
                card.save(update_fields=['batch', 'batch_row_index'])
            else:                                           # par LIAISON : sa ligne change de lot
                line.batch = own
                line.row_index = index
                line.save(update_fields=['batch', 'row_index'])
        for changed in (lot, own):
            total = changed.items.count()
            if changed.total != total:
                changed.total = total
                changed.save(update_fields=['total'])
    logger.info("[derived_cards] famille du lot #%s : %d card(s) dérivée(s) dans leur lot #%s",
                lot.pk, len(derived), own.pk)
    return len(derived)


def derive_cards(source, parts, *, field, reset_fields=None):
    """Range une card par `(rôle, fichier)` de `parts` dans le lot des cards dérivées de `source`
    (`family_lot`) — `fichier` relatif à MEDIA_ROOT, posé dans le champ d'entrée `field` de la
    card. Rend les cards, dans l'ordre de `parts`. `fichier` None : la card garde l'ENTRÉE de sa
    source, que sa copie partage (une card extraite d'un segment, qui en est une coupe —
    `media_marks.extract_segments`) ; `field` n'est alors pas lu.

    `reset_fields` : ce qu'une card DÉRIVÉE pose en plus de la remise à zéro d'une copie (un
    interrupteur qui n'a pas de sens sur elle, l'adresse d'où venait l'entrée de la source). Le
    modèle porte `DerivedCardMixin` et sa fabrique de lot (`make_batch_views`) est déclarée."""
    from django.conf import settings
    from django.db import transaction

    from wama.common.utils.batch_views import element_declaration
    from wama.common.utils.provenance import record_provenance, ref_for
    from wama.common.utils.queue_duplication import duplicate_instance, safe_delete_file

    model = type(source)
    declared = element_declaration(model)
    if declared is None:
        raise LookupError(f"{model._meta.label} : aucune fabrique de lot déclarée (make_batch_views)")
    link = dict(declared['link'])
    naming = declared['item_extra']

    def own_line(card):
        """La ligne d'une card dérivée : nommée d'après elle-même (aucune ligne d'origine)."""
        return naming(card, card) if naming else {}

    reset = {**dict(declared['reset_on_duplicate']), **dict(reset_fields or {})}
    source_file = (getattr(getattr(source, field, None), 'name', '') or '') if field else ''
    cards = []
    with transaction.atomic():
        existing = {card.derived_role: card for card in
                    model.objects.filter(derived_from=source).exclude(derived_role='')}
        lot = family_lot(source, existing.values())
        row = 'row_index' if link.get('item_model') is not None else link.get('row_field')
        for role, rel in parts:
            card = existing.get(role)
            if rel is None:
                # L'entrée de la source, partagée par la copie : ni fichier à poser, ni provenance.
                if card is None:
                    card = duplicate_instance(source, clear_fields=list(declared['output_fields']),
                                              reset_fields={**reset, 'derived_from': source,
                                                            'derived_role': role})
                    lot = _attach_derived(card, source, lot, declared, link, row, own_line)
                cards.append(card)
                continue
            if card is not None:
                if (getattr(getattr(card, field, None), 'name', '') or '') != rel:
                    safe_delete_file(card, field)         # la relance remplace l'ancienne piste
                    setattr(card, field, rel)
                    card.save(update_fields=[field])
            else:
                values = {**reset, 'derived_from': source, 'derived_role': role, field: rel}
                card = duplicate_instance(source, reset_fields=values,
                                          clear_fields=list(declared['output_fields']))
                lot = _attach_derived(card, source, lot, declared, link, row, own_line)
            # D'où vient le FICHIER : l'entrée de la card source, dont il est une piste.
            origin = ref_for(os.path.join(settings.MEDIA_ROOT, source_file)) if source_file else ''
            record_provenance(card, field, kind='app', ref=origin,
                              original_name=os.path.basename(rel),
                              source_path=os.path.join(settings.MEDIA_ROOT, rel))
            cards.append(card)
        if lot is not None:
            total = lot.items.count()
            if getattr(lot, 'total', total) != total:
                lot.total = total
                lot.save(update_fields=['total'])
    logger.info("[derived_cards] %s#%s : %d card(s) dérivée(s) dans le lot #%s", model.__name__,
                source.pk, len(cards), getattr(lot, 'pk', None))
    return cards


def _attach_derived(card, source, lot, declared, link, row, own_line):
    """Range une card dérivée NEUVE dans le lot de sa famille, à la suite ; la PREMIÈRE d'une source
    seule ouvre LEUR lot (`family_lot`) — avec les champs de lot que l'app déclare (`batch_extra` :
    le domaine de l'imager, la nature du converter), lus sur le lot de la source comme pour la copie
    d'une card (`place_copy`). Rend le lot."""
    from django.db.models import Max

    from wama.common.utils.batch_common import attach_to_batch, batch_of, open_lot
    if lot is None:
        lot = open_lot(declared['batch_model'], card.user, like=batch_of(source),
                       batch_extra=declared.get('batch_extra'))
        attach_to_batch(card, lot, 0, item_extra=own_line(card) or None, **link)
    else:
        nxt = (lot.items.aggregate(m=Max(row))['m'] or 0) + 1
        attach_to_batch(card, lot, nxt, item_extra=own_line(card) or None, **link)
    return lot
