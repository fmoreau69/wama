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
import copy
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

#: Le rôle d'une partie AJOUTÉE par la personne (2026-12-31, `CARD_DESIGN` « La card d'entrée imbriquée ») : une piste
#: qu'on joint à celles d'un morceau. Son NUMÉRO fait son identité, pas son fichier : il se remplace, elle reste.
ADDED_ROLE = 'added:'

#: Les SORTES de cards dérivées, lues sur leur rôle (`role_kind`) — une seule lecture pour toutes.
SEGMENT, VARIATION, PART, ADDED = 'segment', 'variation', 'part', 'added'

#: Ce que dit une partie ajoutée, devant son numéro : ni son fichier (il change), ni une virgule (elle se tape en liste).
ADDED_LABEL = 'Ajout '

#: Longueur du rôle (colonne `DerivedCardMixin.derived_role`).
ROLE_MAX = 64

#: Ce qu'un rôle ne porte jamais : les séparateurs d'une liste TAPÉE de parties (`part_names`).
_ROLE_FORBIDDEN = (',', ';', '\n', '\r')

#: La marque d'une COPIE ⧉ d'une variation (décision D-c du 2026-12-09 : « ⧉ d'une variation donne
#: une nouvelle variation de la même famille ») : `<rôle> #2` — le rôle reste unique sous la source,
#: et la copie reste au plan tant que la variation copiée y est (`variation_base`).
COPY_MARK = ' #'


def role_kind(role) -> str:
    """La SORTE d'une card dérivée, lue sur son rôle : `SEGMENT` (extraite d'un ou plusieurs
    segments), `VARIATION` (une card du plan d'essais de sa source), `PART` (une partie produite par
    un process de la source — une piste séparée), `ADDED` (une partie jointe par la personne, avec SON
    fichier) ; '' pour une card qui ne dérive de rien."""
    role = str(role or '')
    if not role:
        return ''
    if role.startswith((SEGMENT_ROLE, SEGMENTS_ROLE)):
        return SEGMENT
    if role.startswith(VARIATION_ROLE):
        return VARIATION
    if role.startswith(ADDED_ROLE):
        return ADDED
    return PART


def added_role(taken=()) -> str:
    """Le rôle d'une partie ajoutée NEUVE : le numéro qui suit le plus grand de `taken` — des rôles, et des noms tapés
    ou réglés (« Ajout 2 ») : une partie neuve ne naît pas sous le nom d'une ancienne, donc coupée ou baissée d'avance."""
    return f'{ADDED_ROLE}{max(map(added_number, taken), default=0) + 1}'


def added_number(name) -> int:
    """Le numéro de la partie ajoutée que `name` désigne, par son rôle ou son libellé ; 0 sinon."""
    name = str(name or '').strip().casefold()
    tail = name.removeprefix(ADDED_ROLE) if name.startswith(ADDED_ROLE) else name.removeprefix(ADDED_LABEL.casefold())
    return int(tail) if tail != name and tail.strip().isdigit() else 0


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
        # Le modèle par son nom court (celui des pastilles et du plan du lot), puis ses réglages ;
        # une copie ⧉ le dit à la fin (`COPY_MARK`).
        base = variation_base(role)
        copy = role[len(base) + len(COPY_MARK):] if base != role else ''
        model_key, _amp, rest = base[len(VARIATION_ROLE):].partition('&')
        try:
            from wama.common.app_about import short_name
            model = short_name(model_key) if model_key else ''
        except Exception:
            model = model_key
        shown = ' · '.join(part for part in (model, rest.replace('&', ' · ')) if part)
        if copy:
            shown = f'{shown} (copie {copy})'
        return shown or role
    if role.startswith(ADDED_ROLE):
        return f'{ADDED_LABEL}{added_number(role)}'
    return role


def variation_base(role) -> str:
    """Le rôle d'une variation sans sa marque de copie ⧉ (`COPY_MARK`) — le rôle tel quel sinon."""
    role = str(role or '')
    head, mark, tail = role.rpartition(COPY_MARK)
    return head if mark and head.startswith(VARIATION_ROLE) and tail.isdigit() else role


def common_kind(cards) -> str:
    """La sorte que ces cards ont en COMMUN (`role_kind`) ; '' sans card, ou quand elles se mêlent. Séparées ou
    ajoutées, les parties d'un morceau sont ses parties."""
    kinds = {PART if (kind := role_kind(getattr(card, 'derived_role', ''))) == ADDED else kind for card in cards or ()}
    return kinds.pop() if len(kinds) == 1 else ''


def copy_role(card) -> str:
    """Le rôle d'une COPIE ⧉ de `card` (décision D-c du 2026-12-09) : une variation copiée devient une
    nouvelle variation de la même famille, son rôle marqué `#n`, unique sous la source ; celle d'une partie
    AJOUTÉE en est une autre ; les autres cards dérivées gardent le rôle copié."""
    role = getattr(card, 'derived_role', '') or ''
    source_id = getattr(card, 'derived_from_id', None)
    if role_kind(role) not in (VARIATION, ADDED) or not source_id:
        return role
    base = variation_base(role)
    taken = set(type(card).objects.filter(derived_from_id=source_id)
                .values_list('derived_role', flat=True))
    if role_kind(role) == ADDED:
        return added_role(taken)
    number = 2
    while True:
        tail = f'{COPY_MARK}{number}'
        candidate = base[:ROLE_MAX - len(tail)] + tail
        if candidate not in taken:
            return candidate
        number += 1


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


def part_source(card):
    """La card dont `card` est une PARTIE (`PART` : une piste séparée) — celle dont un process l'a TIRÉE,
    donc celle dont elle tient l'axe ; la card elle-même si elle n'est la partie de rien. On remonte tant
    que l'étage quitté est une partie, et l'on s'arrête à la première card qui a SON axe : un EXTRAIT (ses
    bornes : la piste a été tirée de ses seules plages gardées), une VARIATION (ses propres gestes), ou un
    étage que sa propre card coupe. Ce qui se mesure sur le morceau (sa pulsation, ses mesures) se lit là,
    aux pointages de la coupe de cette card-là — jamais sur la racine de la lignée (`origin_of`) : relecteur
    neuf du 2026-12-24, la piste d'un EXTRAIT recevait la grille du morceau ENTIER, sur un autre axe que le
    sien.

    Une VARIATION, au DÉPART de la remontée, tient lieu de sa source : elle en rejoue le FICHIER, avec ses
    propres gestes. Celle d'une PISTE suit donc le morceau de cette piste (relecteur neuf sur `7afb1da65` :
    elle perdait la grille de son morceau) ; celle d'un morceau ou d'un extrait n'est la partie de rien —
    elle-même, avec SA coupe et non celle de sa source (relecteur neuf sur `f50d7d75b` : traversée partout,
    la variation d'un morceau coupé APRÈS elle recevait une grille décalée de la durée masquée)."""
    from wama.common.utils.media_marks import card_cuts
    start, hops = card, 0
    while (role_kind(getattr(start, 'derived_role', '')) == VARIATION and hops < ORIGIN_DEPTH
           and getattr(start, 'derived_from_id', None) and start.derived_from is not None):
        start, hops = start.derived_from, hops + 1
    if start is not card and role_kind(getattr(start, 'derived_role', '')) != PART:
        return card
    seen, step = set(), start
    while (getattr(step, 'derived_from_id', None) and step.pk not in seen and len(seen) < ORIGIN_DEPTH
           and role_kind(getattr(step, 'derived_role', '')) == PART
           and not (seen and card_cuts(step))):
        seen.add(step.pk)
        source = step.derived_from
        if source is None:
            break
        step = source
    # La piste dont le morceau n'est plus là (source retirée) n'a plus d'origine : sa variation reste
    # elle-même, avec ses gestes — pas la piste, dont la coupe n'est pas la sienne (relecteur neuf sur
    # `a81a64c26`).
    return card if step is start and start is not card else step


def time_origin(card):
    """La card d'ORIGINE dont `card` tient ENCORE le temps, à l'échantillon près — None sinon. Une
    PARTIE (`PART` : une piste séparée) garde l'axe du morceau dont un process l'a tirée tant que
    rien n'est coupé, ni chez elle ni à un étage de sa lignée (`media_marks.card_cuts`) : un EXTRAIT
    a ses propres bornes, une VARIATION rejoue la même entrée (rien à comparer à l'écoute — ⚠ alors
    que `part_source` donne à la variation d'une piste les mesures du morceau : deux remontées, deux
    règles, à ramener à une), et une coupe déplace le temps de la card qui la porte. Lu par les versions d'écoute d'une page
    (`Surface.sources_of`, 2026-12-24, Fabien : « une card piste non modifiée devrait suivre la card
    source […] et permettre le switch de source de lecture pour comparaison »)."""
    from wama.common.utils.media_marks import card_cuts
    seen, step = set(), card
    while getattr(step, 'derived_from_id', None):
        if (step.pk in seen or len(seen) >= ORIGIN_DEPTH
                or role_kind(getattr(step, 'derived_role', '')) != PART or card_cuts(step)):
            return None
        seen.add(step.pk)
        step = step.derived_from
        if step is None:
            return None
    if step is card or card_cuts(step):
        return None
    return step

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
    qui a ses propres dérivées les porte de la même façon.

    De plusieurs lots (l'un est le ⧉ de l'autre), le PREMIER ouvert (2026-12-31) : c'est celui du morceau."""
    from wama.common.utils.batch_common import batch_of
    for card in sorted(derived, key=lambda one: one.pk):
        lot = batch_of(card)
        if lot is not None:
            return lot
    return None


def cut_families(objects, new_owner) -> int:
    """`objects` passent à `new_owner` (`card_transfer`) : une famille ne reste pas à cheval sur deux
    comptes (2026-12-27). `derive_cards` retrouve les cards d'une source par `derived_from`, quel que soit
    leur propriétaire : relancer une source cédée réécrivait les pistes restées chez l'ancien, et
    l'inverse. Le lien de FAMILLE est coupé dans les deux sens, sauf entre cards cédées ensemble ou déjà
    chez le nouveau ; son lien de FILIATION, lui, reste et dit d'où la card vient. Rend combien."""
    inside = {(type(o), o.pk) for o in objects}
    cut = set()
    for obj in objects:
        model = type(obj)
        if not hasattr(model, 'derived_from'):
            continue
        parent = obj.derived_from if obj.derived_from_id else None
        if parent is not None and (model, parent.pk) not in inside and parent.user_id != new_owner.pk:
            cut.add((model, obj.pk))
        for child in model._default_manager.filter(derived_from=obj).exclude(user=new_owner):
            if (model, child.pk) not in inside:
                cut.add((model, child.pk))
    for model, pk in cut:
        model._default_manager.filter(pk=pk).update(derived_from=None)
    return len(cut)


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
    from wama.common.services.card_transfer import lots_follow
    from wama.common.utils.batch_common import open_lot
    declared = element_declaration(model) or {}
    with transaction.atomic(), lots_follow(derived, lot.user):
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


def element_schema(item) -> list:
    """Le schéma de réglages de l'ÉLÉMENT `item`, tel que sa fabrique de lot le déclare
    (`batch_views.element_declaration`) — [] sans déclaration."""
    from wama.common.utils.batch_views import element_declaration
    schema = (element_declaration(type(item)) or {}).get('schema')
    return list((schema(item) if callable(schema) else schema) or [])


def several_settings(item, schema=None) -> dict:
    """{nom: [valeurs]} des réglages que `item` tient en PLUSIEURS valeurs — ceux qui le peuvent
    (`Param.several`, déduit) et dont la valeur est une liste (`auto_model.several_values`), dans
    l'ordre du schéma. {} pour une card dont chaque réglage n'a qu'une valeur.
    Un réglage qui COMBINE son « Auto (plusieurs modèles) » dans la card (`Param.auto_combines`,
    2026-12-23) et ne tient que `["auto"]` n'en tient pas plusieurs : la card joue sa combinaison."""
    from wama.common.utils.auto_model import AUTO, several_values
    from wama.common.utils.param_schema import _pget
    out = {}
    for p in (element_schema(item) if schema is None else schema):
        name = _pget(p, 'name')
        if name and _pget(p, 'several'):
            many = several_values(getattr(item, name, None))
            if many is not None and not (_pget(p, 'auto_combines') and many == [AUTO]):
                out[name] = many
    return out


def varied_settings(card) -> tuple:
    """Les réglages qui DISTINGUENT une variation de ses sœurs : ceux que sa source tient en plusieurs
    valeurs (`several_settings`). Ils sont à elle — la ⚙ du lot, « promouvoir » et « réaligner » ne les
    écrivent pas (`WAMA_QUALITE §10.12.1` point 4). () pour toute autre card."""
    if role_kind(getattr(card, 'derived_role', '')) != VARIATION:
        return ()
    source = getattr(card, 'derived_from', None)
    return tuple(several_settings(source)) if source is not None else ()


def settings_follow(source, before: dict, *, user=None) -> list:
    """Un réglage changé sur la SOURCE d'un plan d'essais va à ses variations déjà nées (Fabien, 2026-12-29 :
    les étapes que le lot joue se règlent par la ⚙ de la card source). Sans cela seul ce qui VARIE leur
    arrivait (`derive_cards`, au lancement) et le reste de la ⚙ restait sans effet sur elles.

    La règle d'une version qui suit son originale (`fork_follow`), réglage par réglage : une variation qui
    tenait la valeur d'AVANT (`before`, `batch_views.columns_snapshot`) prend la nouvelle ; celle qui a la
    sienne la garde. Jamais ce qui les distingue : ce que la source tient, ou tenait, en plusieurs valeurs.
    Les parts et les extraits ne suivent pas : leur entrée n'est pas la sienne. Rend les cards changées ;
    ne lève jamais (le réglage de la source est enregistré)."""
    if not before or not hasattr(type(source), 'derived_from') or getattr(source, 'pk', None) is None:
        return []
    from wama.common.services import card_history
    from wama.common.services.fork_follow import _settings
    from wama.common.services.revisions import OPTIONS_CONTAINER, json_safe
    from wama.common.utils.batch_views import lay_settings
    try:
        cards = [card for card in type(source).objects.filter(derived_from=source).order_by('pk')
                 if role_kind(card.derived_role) == VARIATION]
        if not cards:
            return []
        former = copy.copy(source)
        for name, value in before.items():
            setattr(former, name, value)
        aside = {*several_settings(source), *several_settings(former)}
        options = before.get(OPTIONS_CONTAINER)
        was = {**(options if isinstance(options, dict) else {}), **before}
        # Une OPTION jamais posée est absente de `was` : elle valait « rien », sur la source comme sur ses variations.
        # Une COLONNE absente n'a pas changé (`before` partiel : « Tout lancer » ne donne que ce qu'il a posé).
        columns = {field.name for field in type(source)._meta.concrete_fields}
        moved = {name: value for name, value in _settings(source).items()
                 if name not in aside and json_safe(was.get(name)) != value
                 and (name in was or (OPTIONS_CONTAINER in before and name not in columns))}
        changed = []
        for card in cards:
            held = _settings(card)
            laid = {name: value for name, value in moved.items() if held.get(name) == json_safe(was.get(name))}
            if laid:
                lay_settings(card, laid, user=user, place=card_history.SOURCE)
                changed.append(card)
        return changed
    except Exception:
        logger.exception("réglages de #%s vers ses variations", source.pk)
        return []


def variation_parts(source, schema=None, *, user=None) -> list:
    """`[(rôle, {réglage: valeur})]` — une VARIATION par combinaison des valeurs que `source` tient en
    plusieurs (`several_settings`), dans l'ordre du schéma (le produit des listes). Le réglage de
    modèle (un select du CATALOGUE) qui tient « auto » le TIRE en plusieurs modèles
    (`auto_model.draw_several`, pour le compte et au curseur de la card) ; le premier réglage de
    catalogue nomme le modèle du rôle (`variation_role`), les autres s'y disent par leur valeur. Les
    mêmes valeurs rendent les mêmes rôles. [] pour une source sans plusieurs valeurs.
    Sous `Param.auto_combines` (2026-12-23), « auto » ne se tire pas en plusieurs variations : il est
    UNE variation, qui tient `["auto"]` et combine ses modèles dans la card (`several_settings`)."""
    from itertools import product

    from wama.common.utils.auto_model import AUTO, draw_several, is_auto
    from wama.common.utils.param_schema import _pget
    schema = element_schema(source) if schema is None else schema
    held = several_settings(source, schema)
    if not held:
        return []
    app_id = source._meta.app_label
    axes, combined = [], set()
    for p in schema:
        name = _pget(p, 'name')
        if name not in held:
            continue
        catalog = _pget(p, 'options_source') == 'catalog'
        values = held[name]
        if catalog and _pget(p, 'auto_combines'):
            combined.add(name)
        elif catalog and any(is_auto(v) for v in values):
            values = draw_several(values, app_id=app_id, field=name, item=source,
                                  user=user or getattr(source, 'user', None))
        if values:
            axes.append([(name, catalog, value) for value in values])
    if not axes:
        return []
    # Le modèle du rôle : le sélecteur de modèle de la card quand il varie, sinon le premier réglage
    # de catalogue (2026-12-26 : un autre choix de catalogue peut varier — le modèle de débruitage).
    from wama.common.utils.detail_registry import DetailRegistry
    catalogs = [axis[0][0] for axis in axes if axis[0][1]]
    engine = DetailRegistry.engine_field(app_id)
    model_name = engine if engine in catalogs else next(iter(catalogs), None)
    first = {axis[0][0]: axis[0][2] for axis in axes}
    parts, seen = [], set()
    for combination in product(*axes):
        values = {name: value for name, _catalog, value in combination}
        model = values.get(model_name, '') if model_name else ''
        # Ce que la combinaison FAIT (`effective_combination`) : deux combinaisons qui font la même
        # chose rendent le même rôle, donc UNE variation — la « Meilleure version » ne compte pas
        # deux fois la même.
        values, unread = effective_combination(source, values, model_name, first)
        role = variation_role(model, [(name, value) for name, value in values.items()
                                      if name != model_name and name not in unread])
        if role not in seen:
            seen.add(role)
            parts.append((role, {name: ([AUTO] if name in combined and is_auto(value) else value)
                                 for name, value in values.items()}))
    return parts


def effective_combination(source, values: dict, model_name=None, first=None) -> tuple:
    """`(valeurs, réglages non lus)` — ce qu'une combinaison de valeurs du plan d'essais de `source`
    FAIT réellement, par les règles du pipeline (2026-12-26, plusieurs valeurs d'un pré- ou
    post-traitement) : l'interrupteur d'une étape y vaut ce que l'étape fera — activée par lui,
    par le modèle ou par une autre étape qui l'impose (`AppPipeline.switched_on` : le débruitage
    impose le nivellement) ; un réglage que ne lisent que des étapes éteintes n'est LU par rien —
    il prend la première valeur de sa liste (`first`) et ne distingue pas la variation. Le réglage
    qui nomme le modèle de la variation (`model_name`) n'est jamais touché. Sans pipeline, ou si la
    règle ne se lit pas : les valeurs telles quelles — jamais une variation de moins par erreur.

    La combinaison se juge sur une COPIE EN MÉMOIRE de la source qui porte ses valeurs, jamais
    enregistrée."""
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.utils.auto_model import is_auto
    try:
        pipeline = pipeline_of(source)
        if pipeline is None:
            return dict(values), set()
        ghost = copy.copy(source)
        for name, value in values.items():
            setattr(ghost, name, value)
        model = values.get(model_name) if model_name else None
        model_key = model if isinstance(model, str) and model and not is_auto(model) else None
        toggles = {spec.toggle for spec in pipeline.specs if spec.toggle}
        out, read = dict(values), {}
        for spec in pipeline.ordered():
            on = pipeline.switched_on(spec, ghost, model_key)
            if spec.toggle in values and spec.toggle != model_name:
                out[spec.toggle] = on
            for name in pipeline.watched_of(spec):
                if name in values:
                    read[name] = read.get(name, False) or on
        unread = {name for name, lit in read.items()
                  if not lit and name != model_name and name not in toggles}
        for name in unread:
            out[name] = (first or {}).get(name, out[name])
        return out, unread
    except Exception:
        logger.exception("combinaison effective de #%s", getattr(source, 'pk', None))
        return dict(values), set()


def derive_variations(source, *, user=None) -> list:
    """Les VARIATIONS de `source` (`WAMA_QUALITE §10.12.1`, marche 7 de l'ordonnanceur de lot) : une
    card par combinaison de ses valeurs (`variation_parts`), COPIE de la source qui en partage
    l'entrée, rangée dans le lot de sa famille (`derive_cards`) avec SES valeurs à la place des listes.
    Les mêmes valeurs réutilisent les mêmes cards. Rend les cards, dans l'ordre des combinaisons."""
    parts = variation_parts(source, user=user)
    if not parts:
        return []
    return derive_cards(source, [(role, None, values) for role, values in parts], field=None)


def derive_cards(source, parts, *, field, reset_fields=None):
    """Range une card par `(rôle, fichier)` de `parts` dans le lot des cards dérivées de `source`
    (`family_lot`) — `fichier` relatif à MEDIA_ROOT, posé dans le champ d'entrée `field` de la
    card. Rend les cards, dans l'ordre de `parts`. `fichier` None : la card garde l'ENTRÉE de sa
    source, que sa copie partage (une card extraite d'un segment, qui en est une coupe —
    `media_marks.extract_segments`) ; `field` n'est alors pas lu.

    `reset_fields` : ce qu'une card DÉRIVÉE pose en plus de la remise à zéro d'une copie (un
    interrupteur qui n'a pas de sens sur elle, l'adresse d'où venait l'entrée de la source). Le
    modèle porte `DerivedCardMixin` et sa fabrique de lot (`make_batch_views`) est déclarée.

    Une part peut porter ses PROPRES valeurs, `(rôle, fichier, {réglage: valeur})` (2026-12-21, les
    variations, `derive_variations`) : posées à la naissance de la card, et reposées sur une card
    réutilisée — ses valeurs font son identité, comme le rôle."""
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
        # La PREMIÈRE née de chaque rôle (la dernière lue) : la copie ⧉ d'une piste garde son rôle sous la
        # même source, et la relance écrivait dans l'une ou l'autre (2026-12-26).
        existing = {card.derived_role: card for card in
                    model.objects.filter(derived_from=source).exclude(derived_role='').order_by('-pk')}
        lot = family_lot(source, existing.values())
        row = 'row_index' if link.get('item_model') is not None else link.get('row_field')
        for part in parts:
            role, rel = part[0], part[1]
            own = dict(part[2]) if len(part) > 2 and part[2] else {}
            card = existing.get(role)
            if card is not None and own:
                changed = [name for name, value in own.items() if getattr(card, name, None) != value]
                for name in changed:
                    setattr(card, name, own[name])
                if changed:
                    card.save(update_fields=changed)
            if rel is None:
                # L'entrée de la source, partagée par la copie : ni fichier à poser, ni provenance.
                if card is None:
                    card = duplicate_instance(source, clear_fields=list(declared['output_fields']),
                                              reset_fields={**reset, **own, 'derived_from': source,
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
                values = {**reset, **own, 'derived_from': source, 'derived_role': role, field: rel}
                card = duplicate_instance(source, reset_fields=values,
                                          clear_fields=list(declared['output_fields']))
                lot = _attach_derived(card, source, lot, declared, link, row, own_line)
            cards.append(card)
            if role_kind(role) == ADDED:
                continue                      # son fichier ne vient pas de la source : qui l'ajoute dit d'où il vient
            # D'où vient le FICHIER : l'entrée de la card source, dont il est une piste.
            origin = ref_for(os.path.join(settings.MEDIA_ROOT, source_file)) if source_file else ''
            record_provenance(card, field, kind='app', ref=origin,
                              original_name=os.path.basename(rel),
                              source_path=os.path.join(settings.MEDIA_ROOT, rel))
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
