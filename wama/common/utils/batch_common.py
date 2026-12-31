"""
WAMA Common — Orchestration batch (côté serveur).

Le PARSING des fichiers batch vit dans ``batch_parsers.py`` ; l'UI de détection
et de prévisualisation dans ``static/common/js/batch-import.js`` +
``templates/common/batch_detect_bar.html``.

Ce module formalise la partie restante, jusqu'ici dupliquée/spécifique :
  - regrouper des fichiers par NATURE (image/vidéo/audio/document) — nécessaire
    quand les réglages de sortie sont communs au batch (ex. Converter) ;
  - créer/consolider un batch-of-N à partir d'items déjà créés, via des
    callbacks fournis par chaque app (chaque app conserve son modèle batch).

Conçu pour être branché progressivement dans TOUTES les apps génériques
(on commence par le Converter). Reader/Synthesizer peuvent y migrer ensuite
sans changement de comportement.
"""

import logging
from collections import OrderedDict
from typing import Callable, Iterable, List, Optional, Sequence

logger = logging.getLogger(__name__)


def group_paths_by_nature(paths: Sequence[str],
                          classifier: Callable[[str], Optional[str]]) -> "OrderedDict[str, List[str]]":
    """Regroupe des chemins par nature de média, en conservant l'ordre d'apparition.

    Args:
        paths:      chemins (ou noms) de fichiers.
        classifier: fonction ``path -> nature`` (ex. 'image'|'video'|'audio'|
                    'document'|'archive') ou ``None`` si non supporté.

    Returns:
        OrderedDict {nature: [paths…]} — les chemins non classables (classifier
        renvoie None) sont ignorés. Permet à l'appelant de créer UN batch par
        nature (réglages de sortie communs à chaque batch).
    """
    groups: "OrderedDict[str, List[str]]" = OrderedDict()
    for p in paths:
        nature = classifier(p)
        if not nature:
            continue
        groups.setdefault(nature, []).append(p)
    return groups


def consolidate_into_batch(items: Iterable,
                           *,
                           create_batch: Callable[[int], object],
                           link_item: Callable[[object, object, int], None],
                           unwrap_singletons: Optional[Callable[[List], None]] = None):
    """Crée UN batch-of-N reliant ``items`` (généralise la consolidation reader).

    Chaque app fournit les opérations propres à son modèle batch :

        create_batch(total)            -> instance batch (ex. BatchReadingItem)
        link_item(batch, item, index)  -> crée le lien batch↔item
        unwrap_singletons(item_ids)    -> (optionnel) supprime les batch-of-1
                                          créés au préalable pour ces items
                                          (cas reader : import wrappe en
                                          batch-of-1, puis on consolide).

    Returns:
        l'instance batch créée, ou ``None`` si aucun item.
    """
    items = list(items)
    if not items:
        return None
    if unwrap_singletons:
        unwrap_singletons([getattr(i, 'id', i) for i in items])
    batch = create_batch(len(items))
    for idx, item in enumerate(items):
        link_item(batch, item, idx)
    return batch


def group_into_batches_by_nature(items,
                                 *,
                                 nature_of: Callable[[object], str],
                                 create_batch: Callable[[str, int], object],
                                 link_item: Callable[[object, object, int], None],
                                 unwrap_singletons: Optional[Callable[[List], None]] = None):
    """Crée UN batch PAR NATURE — **règle générale** de regroupement batch (conventions §9).

    Règle unifiée pour TOUTES les apps :
      - app mono-nature → ``nature_of`` renvoie une constante → un seul batch
        (comportement identique à une consolidation simple) ;
      - app multi-natures (image/vidéo/audio/document…) → un batch par nature
        (réglages cohérents par groupe, UI plus lisible).

    Callbacks fournis par l'app (chaque app garde son modèle batch) :
        nature_of(item)              -> str (nature)
        create_batch(nature, total)  -> instance batch (la nature peut être ignorée
                                        si l'app ne la stocke pas sur le batch)
        link_item(batch, item, idx)  -> lien batch↔item
        unwrap_singletons(item_ids)  -> (optionnel) supprime les batch-of-1 préalables

    Returns: liste des batchs créés (un par nature, dans l'ordre d'apparition).

    ⚠⚠ `nature_of` A UN JUMEAU, ET IL EST OBLIGATOIRE (2026-09-04, remarque de Fabien pendant
    le chantier drag&drop). Cette fonction décide de ce qui peut cohabiter dans un lot **à
    l'import**. Le drag&drop pose exactement la même question **après coup** — « ces deux cards
    peuvent-elles fusionner ? » — et la réponse doit venir de la MÊME déclaration, sinon les
    deux chemins divergent : l'import refuserait de mélanger image et vidéo pendant que le
    glisser-déposer le permettrait, dans la même app, le même jour.

    Donc : toute app qui passe `nature_of` ICI passe la MÊME fonction en `group_key=` à
    `make_queue_manipulation_views[_direct]`. Ce n'est pas une recommandation — c'est vérifié
    par `wama/common/tests/tests_queue_dnd.py::…nature_a_son_jumeau_group_key`, précisément pour que
    la règle ne repose pas sur la mémoire du prochain (leçon « une garde se pose avec ses
    JUMEAUX »). Nommer la fonction plutôt que l'écrire en lambda est ce qui rend le partage
    possible ET lisible.
    """
    items = list(items)
    if not items:
        return []
    if unwrap_singletons:
        unwrap_singletons([getattr(i, 'id', i) for i in items])
    by_nature: "OrderedDict[str, List]" = OrderedDict()
    for it in items:
        by_nature.setdefault(nature_of(it), []).append(it)
    batches = []
    for nature, group in by_nature.items():
        batch = create_batch(nature, len(group))
        for idx, it in enumerate(group):
            link_item(batch, it, idx)
        batches.append(batch)
    return batches


# ---------------------------------------------------------------------------
# Batch UNIFIÉ — « tout est batch » (le batch-of-1 est rendu comme card simple).
# Généralise les helpers jusqu'ici dupliqués transcriber/composer/describer
# (audit empirique PROJECT_STATUS §20bis, 2026-07-06).
# ---------------------------------------------------------------------------

def wrap_in_batch(item, *, batch_model, item_model, fk_name, item_extra=None,
                  batch_extra=None):
    """Enveloppe UN item métier dans un batch-of-1 (règle « tout est batch »).

    Args:
        item        : objet métier (Transcript, ComposerGeneration, Description…) ; porte ``.user``.
        batch_model : modèle batch de l'app (ex. BatchTranscript).
        item_model  : modèle de liaison (ex. BatchTranscriptItem).
        fk_name     : nom de la FK métier sur le modèle de liaison (ex. 'transcript').
        item_extra  : dict OU callable(item)->dict de champs supplémentaires du LIEN
                      (ex. composer : output_filename).
        batch_extra : dict OU callable(item)->dict de champs supplémentaires du BATCH
                      (ex. imager : ``{'domain': 'video'}`` — sa file est scopée par onglet).
                      Sans ça, un batch-of-1 créé ici retombait sur le défaut du modèle et
                      une vidéo isolée de son batch atterrissait dans l'onglet Images.
                      Même nom que dans ``make_queue_manipulation_views_direct`` — vocabulaire
                      déjà en place, l'asymétrie entre les deux variantes était le défaut.
    """
    bkw = {'user': item.user, 'total': 1}
    if batch_extra:
        bkw.update(batch_extra(item) if callable(batch_extra) else dict(batch_extra))
    batch = batch_model.objects.create(**bkw)
    attach_to_batch(item, batch, 0, item_model=item_model, fk_name=fk_name, item_extra=item_extra)
    from wama.common.services.card_transfer import align_lot, opened
    if opened(item):              # une card PARTAGÉE qui n'avait plus de lot (reprise par un autre propriétaire) :
        align_lot(batch, type(item), item.user)      # sans la ligne du lot, elle disparaîtrait de la file des autres
    return batch


def attach_to_batch(element, batch, row_index, *, item_model=None, fk_name=None,
                    item_extra=None, batch_attr='batch', row_field='batch_row_index'):
    """Rattache UN élément à un lot EXISTANT, à la ligne `row_index` — les deux formes du dépôt.

      • par LIAISON (`item_model` donné) : crée la ligne `item_model(batch=…, <fk_name>=élément,
        row_index=…)` — l'idiome des 9 apps, que `wrap_in_batch`, les fabriques de manipulation
        et les vues GÉNÉRÉES écrivaient chacun de leur côté (2026-09-22 : trois copies du même
        `objects.create`, plus une quatrième dans le code généré) ;
      • à FK DIRECTE (`item_model` absent, converter) : pose `<batch_attr>` et `<row_field>` sur
        l'élément et le sauve.

    Rend la ligne de liaison créée, ou l'élément lui-même en forme directe.
    `item_extra` : dict ou callable(élément)->dict — champs supplémentaires de la LIAISON
    (composer : `output_filename`), comme dans `wrap_in_batch`.
    """
    if item_model is not None:
        kwargs = {batch_attr: batch, 'row_index': row_index, fk_name: element}
        if item_extra:
            kwargs.update(item_extra(element) if callable(item_extra) else dict(item_extra))
        return item_model.objects.create(**kwargs)
    setattr(element, batch_attr, batch)
    setattr(element, row_field, row_index)
    element.save(update_fields=[batch_attr, row_field])
    return element


def place_copy(copy, original, *, batch_model, item_model=None, fk_name=None, item_extra=None,
               batch_extra=None, batch_attr='batch', row_field='batch_row_index', alone=False):
    """La COPIE d'un élément (⧉) prend sa place dans la file : sœur de l'original quand celui-ci
    est la fille d'un VRAI lot (plus d'un élément) qui appartient à celui qui duplique ; sinon dans
    son propre lot d'un. Rend le lot qui la reçoit.

    La règle du composer et du transcriber (2026-07-03 : dupliquer une card seule la changeait en
    lot de deux) et de la card reçue (2026-10-01 : sa copie se range chez celui qui duplique,
    jamais dans le lot d'autrui). Extraite le 2026-11-01 de dix vues `duplicate` écrites à la main :
    l'avatarizer et le describer rejoignaient encore un lot d'un, l'audio de l'enhancer ne
    rejoignait jamais le sien.
    `item_extra` : callable(copie, original)->dict — champs de la LIGNE de liaison (composer :
    `output_filename` de la ligne d'origine), la signature de `make_batch_views` : l'original y
    porte `batch_link`, sa ligne (`link_row_of`), comme un élément lu par `batch_elements`.
    `batch_extra` : dict|callable(lot de l'original)->dict — champs du lot d'un créé pour la copie
    (converter : `media_type`, imager : `domain`), la signature de `make_batch_views` ; sans lot
    d'origine, le lot naît des défauts de son modèle.
    `alone` : la copie est une card SEULE, dans son lot d'un, même quand l'original a des sœurs —
    une card UNITAIRE extraite d'un segment (`media_marks.extract_segments`, 2026-12-10).
    """
    from django.db.models import Max
    if not hasattr(original, 'batch_link'):
        original.batch_link = link_row_of(original)
    extra = item_extra(copy, original) if item_extra is not None else None
    link = {'item_model': item_model, 'fk_name': fk_name, 'item_extra': extra or None,
            'batch_attr': batch_attr, 'row_field': row_field}
    source = batch_of(original)
    if not alone and source is not None and not source.is_unitary and source.user_id == copy.user_id:
        row = 'row_index' if item_model is not None else row_field
        attach_to_batch(copy, source, (source.items.aggregate(m=Max(row))['m'] or 0) + 1, **link)
        source.total = source.items.count()
        source.save(update_fields=['total'])
        return source
    lot = open_lot(batch_model, copy.user, like=source, batch_extra=batch_extra)
    attach_to_batch(copy, lot, 0, **link)
    return lot


def lot_fields(batch_extra, like, user) -> dict:
    """Les champs qu'un lot ouvert pour `user` reprend de `like` (`batch_extra` : dict, ou callable(lot d'origine) -> dict).
    Repris du lot d'un AUTRE compte, sans ses FICHIERS : une copie partage le fichier de lot sans le recopier, ce qui ne tient
    qu'entre les lots d'une même personne (2026-12-30)."""
    from django.db.models import FileField
    if not batch_extra or like is None:
        return {}
    fields = batch_extra(like) if callable(batch_extra) else dict(batch_extra)
    if like.user_id == user.pk:
        return fields
    files = {f.name for f in type(like)._meta.concrete_fields if isinstance(f, FileField)}
    return {name: value for name, value in fields.items() if name not in files}


def open_lot(batch_model, user, *, like=None, batch_extra=None, total=1):
    """Ouvre un lot NEUF pour `user`, avec les champs de lot que l'app déclare (`batch_extra` de
    `make_batch_views` : dict, ou callable(lot d'origine) -> dict — le domaine de l'imager, la
    nature du converter), lus sur `like`, le lot d'où vient ce qu'on y range. Sans lot d'origine,
    il naît des défauts de son modèle. UNE écriture (2026-11-23) pour la copie d'une card
    (`place_copy`), le lot des cards dérivées (`derived_cards.derive_cards`) et la scission d'une
    famille (`derived_cards.split_family`), qui l'écrivaient chacun."""
    return batch_model.objects.create(user=user, total=total, **lot_fields(batch_extra, like, user))


def load_in_import_order(model, ids, user):
    """Charge les objets d'un lot d'ids DANS L'ORDRE des ids (= ordre d'arrivée d'un import)."""
    items = list(model.objects.filter(id__in=ids, user=user))
    pos = {oid: p for p, oid in enumerate(ids)}
    items.sort(key=lambda o: pos.get(o.id, 0))
    return items


def delete_singleton_batches(batch_model, fk_name, user, item_ids):
    """Supprime les batch-of-1 qui enveloppent ces items (cascade sur les LIENS seulement —
    les objets métier survivent). C'est le `unwrap_singletons` standard des consolidations."""
    batch_model.objects.filter(
        user=user, total=1, **{f'items__{fk_name}_id__in': item_ids}
    ).distinct().delete()


def auto_wrap_orphans(user, *, work_model, batch_model, item_model=None, fk_name=None,
                      item_extra=None, batch_extra=None, wrap_group=None, order_by='id',
                      scope=None):
    """Rattache paresseusement (au chargement de page) les items hors batch.

    Les orphelins proviennent des imports serveur (« Envoyer vers » du filemanager…) —
    l'upload JS, lui, enveloppe déjà à la création.

    Stratégie de regroupement :
      - défaut : chaque orphelin → SON batch-of-1 — **la règle depuis 2026-08-14** (10 apps).
        Le regroupement (par nature / of-N) se fait AU MOMENT de l'arrivée groupée
        (`queue_manipulation.consolidate_arrival`, la déclaration de la fabrique), jamais ici :
        indexé sur l'ACCUMULATION, ce wrap fusionnait des envois individuels espacés dans
        le temps dès que la page n'avait pas été chargée entre deux (constat Fabien 14/08,
        anonymizer — la même dérive existait sur enhancer/describer/transcriber).
      - ``wrap_group(orphans)`` : stratégie d'app qui crée les batchs elle-même. ⚠ Ne s'en
        servir QUE si le groupe a un sens indépendant du moment d'arrivée — pas pour
        regrouper « ce qui traîne ».
      - ``batch_extra`` : champs du BATCH créé (ex. imager ``domain``). À préférer à un
        ``wrap_group`` écrit uniquement pour poser un champ : la stratégie par défaut suffit
        alors, et l'app ne réimplémente pas la boucle.

    Les deux formes du dépôt, comme `attach_to_batch` : par LIAISON (`item_model`, `fk_name`), ou à
    FK DIRECTE (sans eux : l'élément porte `batch` — le converter, qui écrivait sa propre boucle
    jusqu'au 2026-11-02, comme l'avatarizer, sans le geste silencieux ni les champs allégés).
    ``scope`` : dict de filtres — les éléments que la file range (converter : pas les jobs
    éphémères d'une conversion rapide, qui n'entrent jamais dans un lot).

    Silencieux par item (un orphelin cassé ne bloque pas la page — comportement historique).
    Une card dont `user` se DESSAISIT (2026-12-23) est sortie de son lot et n'est plus dans sa file :
    elle ne s'y range pas (`card_transfer.relinquished_element_ids`).
    Returns: liste des batchs créés (vide si aucun orphelin).
    """
    from wama.common.services.card_transfer import relinquished_element_ids
    from wama.common.services.demo_replay import queue_owner
    user = queue_owner(user)     # sur une démonstration, la file est celle du compte « Démo »
    mine = work_model.objects.filter(user=user, **(scope or {}))
    gone = relinquished_element_ids(user, work_model)
    if gone:
        mine = mine.exclude(pk__in=gone)
    if item_model is None:
        mine = mine.filter(batch__isnull=True)
    else:
        mine = mine.exclude(id__in=set(
            item_model.objects.filter(batch__user=user).values_list(f'{fk_name}_id', flat=True)))
    orphans = list(without_heavy_fields(mine.order_by(order_by)))
    if not orphans:
        return []
    if wrap_group is not None:
        return wrap_group(orphans) or []
    wrapped = []
    for orphan in orphans:
        try:
            wrapped.append(wrap_in_batch(orphan, batch_model=batch_model,
                                         item_model=item_model, fk_name=fk_name,
                                         item_extra=item_extra, batch_extra=batch_extra))
        except Exception:
            pass
    return wrapped


#: ⚠ La table d'alias vit au DOMICILE DU VOCABULAIRE depuis le 2026-09-17 (marche P2) :
#: `common/models.JOB_STATUS_ALIASES`. Celle qui était écrite ici en dupliquait une autre, à deux
#: entrées près — et aucune des deux ne connaissait `stale` (monde Lab). Nom conservé comme ALIAS
#: de transition : il a des lecteurs hors de ce module.
from wama.common.models import JOB_STATUS_ALIASES as STATUS_ALIASES  # noqa: F401  (ré-export)


def normalized_statuses(works):
    """Statuts des éléments ramenés au vocabulaire commun (SUCCESS/RUNNING/FAILURE/STALE…).

    Commodité OBJET ; pour un état isolé (JSON de nœud, littéral), appeler directement
    `common.models.normalize_job_status`.
    """
    from wama.common.models import normalize_job_status
    return [normalize_job_status(w.status) for w in works]


def status_counts(works):
    """Compteurs d'un lot tels que les affiche sa card mère (`_batch_card.html`).

    Sortis de `build_batches_list` le 2026-09-15 : la suppression d'une card de lot sans
    rechargement de la page doit rendre à la brique JS les MÊMES compteurs que le rendu de la
    file — deux calculs auraient fini par diverger.
    """
    statuses = normalized_statuses(works)
    counts = {
        'success_count': statuses.count('SUCCESS'),
        'running_count': statuses.count('RUNNING'),
        'failure_count': statuses.count('FAILURE'),
        # AWAITING_RESOURCES (02/09) : compté À PART de l'attente ordinaire — le filtre
        # de file « En attente de ressources » repose dessus, et le ranger dans le
        # brouillon rendrait l'état invisible (c'est un état qui appelle un GESTE :
        # baisser le curseur de qualité, ou attendre — cf. common/models.py).
        'awaiting_count': statuses.count('AWAITING_RESOURCES'),
        # STALE (2026-09-17, marche P2) : compté À PART de SUCCESS — le process a réussi, mais
        # son résultat n'est plus à jour. Le ranger avec les terminés dirait « tout est à jour »,
        # ce qui est faux, et ferait disparaître le seul geste qui reste à poser : relancer.
        'stale_count': statuses.count('STALE'),
    }
    counts['has_success'] = counts['success_count'] > 0
    return counts


def _batch_evaluation(works):
    """Comparaison des modèles du lot contre leur référence (`result_evaluation`), ou None.

    Posée ICI, pour toutes les apps d'un coup : une app qui DÉCLARE son évaluation voit la ligne
    de comparaison apparaître sur sa card mère sans une ligne de gabarit ; les autres ne paient
    rien (aucune requête : la surface n'est pas évaluable).
    """
    if not works:
        return None
    # ⚠ Appelée à CHAQUE rendu de file : une mesure en échec ne doit jamais faire tomber la page.
    try:
        from wama.common.services.result_evaluation import batch_evaluation, evaluable_surface_of
        surface = evaluable_surface_of(type(works[0]))
        return batch_evaluation(surface, works) if surface else None
    except Exception:
        logger.warning('[batch] comparaison des modèles du lot impossible', exc_info=True)
        return None


def _batch_agreement(works):
    """Désaccord entre les moteurs d'un lot SANS référence (`result_evaluation.batch_agreement`),
    ou None — même règle que `_batch_evaluation` : rien pour une surface non évaluable, rien pour
    un lot dont aucune entrée n'a plusieurs résultats (le cas ordinaire, sans aucun calcul)."""
    if not works:
        return None
    try:
        from wama.common.services.result_evaluation import batch_agreement, evaluable_surface_of
        surface = evaluable_surface_of(type(works[0]))
        return batch_agreement(surface, works) if surface else None
    except Exception:
        logger.warning('[batch] accord entre moteurs du lot impossible', exc_info=True)
        return None


def _put_aside(works) -> set:
    """Les identifiants (texte) des cards désactivées parmi `works` ; vide, et dit au journal, si leur état est illisible."""
    from wama.common.services.card_activity import inactive_ids
    try:
        return inactive_ids(works)
    except Exception:
        logger.warning('[batch] cards désactivées illisibles', exc_info=True)
        return set()


def lot_measures(works, off=None) -> tuple:
    """`(évaluation, accord)` d'un lot — ce que dit la ligne « Évaluation » de sa card mère : la
    comparaison contre la référence, sinon, et seulement sinon, l'accord ENTRE les moteurs. Lue par la
    file (`build_batches_list`), par l'assistant (`tool_api.get_batch_state`) et par la référence du lot
    (`api_result_reference`). Ses cards ACTIVES seules (2026-12-31), comme son pied et la fusion : un moteur
    laissé de côté ne conclut rien. `off` : les désactivées, déjà lues pour toute la page."""
    off = _put_aside(works) if off is None else off
    works = [work for work in works if str(work.pk) not in off]
    evaluation = _batch_evaluation(works)
    return evaluation, None if evaluation else _batch_agreement(works)


def without_heavy_fields(queryset):
    """`queryset` SANS les champs lourds que son modèle déclare (`QUEUE_DEFERRED_FIELDS`) — pour
    toute lecture de FILE (page, orphelines, réconciliation) qui n'affiche pas ces champs.
    2026-10-02 : les segments du transcriber pesaient 0,4 s par lecture, et la page en faisait
    quatre. Un accès ultérieur au champ le relit (comportement Django des champs différés)."""
    heavy = tuple(getattr(queryset.model, 'QUEUE_DEFERRED_FIELDS', ()) or ())
    return queryset.defer(*heavy) if heavy else queryset


def _works_prefetch(batch_model, items_related, work_attr):
    """Le prefetch des éléments d'une file, SANS les champs lourds de leur modèle (`without_heavy_fields`)."""
    from django.db.models import Prefetch
    path = f'{items_related}__{work_attr}' if work_attr else items_related
    try:
        link_model = batch_model._meta.get_field(items_related).related_model
        work_model = (link_model._meta.get_field(work_attr).related_model if work_attr
                      else link_model)                 # FK directe : les lignes SONT les éléments
    except Exception:
        return path
    if not getattr(work_model, 'QUEUE_DEFERRED_FIELDS', None):
        return path
    return Prefetch(path, queryset=without_heavy_fields(work_model._default_manager.all()))


def build_batches_list(user, *, batch_model, work_attr, items_related='items',
                       order_by='-id', has_output=None, extra=None):
    """Agrégats de file pour le template — contrat de la toolbar commune (``queue_view.py``).

    Returns:
        [{'obj', 'items', 'success_count', 'running_count', 'failure_count',
          'awaiting_count', 'stale_count', 'has_success', 'evaluation', 'agreement',
          'reference'                             # {'source': id de la fille promue | ''}
          [, **extra(batch, items, works)]}, …]   # ou None ; `evaluation`/`agreement` :
                                                  # None hors surface évaluable

    Args:
        work_attr  : nom de la FK métier sur le modèle de liaison ('transcript', 'generation'…) ;
                     None pour la forme à FK DIRECTE (l'élément porte `batch`, ses lignes SONT les
                     éléments : le converter, qui construisait sa file à la main jusqu'au
                     2026-11-02 — sans `awaiting_count`, `stale_count`, évaluation ni accord).
        has_output : callable(work)->bool optionnel — 'has_success' exige alors au moins un
                     SUCCESS avec sortie exploitable (ex. composer : audio_output non vide) ;
                     sinon 'has_success' = success_count > 0.
        extra      : callable(batch, items, works)->dict — enrichissements d'app
                     (ex. transcriber : success_pct + méta communes aux filles).
    """
    # Visibilité : un modèle de batch ayant adopté `ScopedVisibility` fait remonter aussi ce qui
    # est PARTAGÉ avec l'utilisateur (unité / projet / public) ; les autres gardent exactement le
    # comportement d'avant. Opt-in par modèle, donc aucun risque pour les apps non portées.
    #
    # Pourquoi ici et pas dans chaque app : la file est construite à UN seul endroit pour les
    # 10 apps (contrat de la toolbar commune, cf. queue_view.py). Et pourquoi le BATCH est la
    # bonne unité de partage : une card isolée est déjà auto-enveloppée dans son propre batch
    # (cf. `_auto_wrap_orphans`), donc partager ce batch revient à partager la card — sans avoir
    # à faire remonter des works dont le contenant, lui, ne serait pas partagé.
    # ⚠ Par `listable_by`, le domicile de la règle de LISTE (2026-11-02) : un compte de VISITEUR ne
    # liste que ce qu'il possède. Lu ici par `visible_to`, un visiteur aurait hérité des lots
    # publics de tout le parc ; seul le converter (alors ouvert aux visiteurs) appliquait
    # la règle, dans la file qu'il construisait à la main.
    from wama.common.utils.scoping import listable_by
    base = listable_by(batch_model.objects.all(), user)
    # Sur une page de démonstration, la file est celle du scénario, jamais mêlée à celle du compte.
    from wama.common.services.demo_replay import queue_scope
    replayed = queue_scope(user, batch_model)
    if replayed is not None:
        user, base = replayed
    batches = (base
               .prefetch_related(_works_prefetch(batch_model, items_related, work_attr))
               .order_by(order_by))
    # RANGEMENT chez le destinataire (2026-10-02, `WAMA_COLLABORATION §3bis.2`) : une entrée REÇUE
    # qu'il a retirée de sa file n'y figure plus ; les autres portent « reçue de … » et SON ordre
    # manuel. Une requête par page (`reception.lines_for`), aucune pour qui n'a rien reçu.
    from wama.common.services.reception import entry_arrangement, lines_for
    received_lines = lines_for(user, batch_model)
    # RÉFÉRENCE du lot (2026-10-03, `MODES_QUEUE_UX §5ter`) : les réglages que la mère tient —
    # posés par sa ⚙ ou promus d'une fille. Une requête par page ; c'est ce qui dit à la card
    # mère si « ↓ réaligner » a quelque chose à reposer.
    from wama.common.services.batch_settings import references_for
    batches = list(batches)
    references = references_for(batch_model, [b.pk for b in batches])
    kept_limits = {}
    # Les cards désactivées, lues ENSEMBLE pour la page : ni l'évaluation d'un lot ni son pied ne les comptent.
    off = _put_aside([work for batch in batches for it in getattr(batch, items_related).all()
                      if (work := getattr(it, work_attr, None) if work_attr else it) is not None])
    result = []
    for batch in batches:
        arrangement = entry_arrangement(user, batch, received_lines)
        if arrangement is None:
            continue
        # sorted() sur le cache prefetch (pas de .order_by() ici : re-requêterait par batch)
        row_field = 'row_index' if work_attr else 'batch_row_index'
        items = sorted(getattr(batch, items_related).all(),
                       key=lambda it: getattr(it, row_field, 0) or 0)
        # ── Alias NORMALISÉ `elem` (2026-08-24) ───────────────────────────────
        # Chaque app nomme son élément métier autrement sur la liaison — `media`,
        # `generation`, `transcript`, `reading`, `synthesis`, `enhancement`… — et le
        # gabarit devait donc connaître ce nom pour l'atteindre. Résultat : SIX graphies
        # d'`{% include %}` pour un seul geste, ce qui interdisait tout partial commun
        # (mesuré le 2026-08-24 sur les 10 gabarits).
        # Le nom, le commun le CONNAÎT DÉJÀ : c'est `work_attr`, que l'app déclare ici même.
        # On l'expose donc sous un nom unique, et les gabarits cessent de le deviner.
        # ⚠ `elem` et non `work` : côté serveur `work` dit ce qu'on EXÉCUTE (`work_model`,
        # `work_attr`) — mais une FILE affiche un ÉLÉMENT, elle ne l'exécute pas (arbitrage
        # Fabien 2026-08-24). C'est aussi le mot de la doc et des scénarios (« le ⚙ d'un
        # élément », « élément vs lot »). ⚠ Ni `item`, déjà pris par la LIAISON dans
        # `{% for item in batch_info.items %}` — l'écraser est l'ambiguïté que reader avait
        # introduite. Abrégé : il sera écrit ~500 fois dans les gabarits.
        # Posé sur l'instance (pas en base) : aucun champ, aucune migration, aucune requête —
        # la valeur vient du `prefetch_related` juste au-dessus.
        for _it in items:
            _it.elem = getattr(_it, work_attr, None) if work_attr else _it
        if batch.user_id != getattr(user, 'pk', None):
            # Lot REÇU : seulement les cards partagées avec lui (`visible_members`). Le total est
            # recompté EN MÉMOIRE (jamais sauvé) — un lot réduit à une card s'affiche alors en card
            # seule (`is_unitary`), sans toucher aux gabarits.
            shown = {e.pk for e in visible_members(user, batch, [it.elem for it in items if it.elem])}
            # … moins celles que la version de la personne remplace (mode « Modification », `services/forks.py`).
            shown -= arrangement.get('replaced_cards') or set()
            items = [it for it in items if it.elem and it.elem.pk in shown]
            if not items:
                continue
            batch.total = len(items)
        works = [it.elem for it in items if it.elem]
        statuses = normalized_statuses(works)
        evaluation, agreement = lot_measures(works, off)
        row = {'obj': batch, 'items': items, 'inactive': off, **status_counts(works),
               'evaluation': evaluation, 'agreement': agreement,
               # ETA AGRÉGÉE de la card mère (`_batch_card.html`, `data-eta-ids`, lue par
               # `wama-eta.js`) — un CSV. Posée ICI le 2026-10-16 : huit apps la recalculaient
               # chacune dans leur `extra`, deux l'avaient oubliée (imager, avatarizer : lot sans
               # ETA), et une la passait en LISTE (synthesizer : `"[12, 13]"` ne se découpe pas en
               # identifiants, l'ETA du lot restait vide).
               'eta_ids': ','.join(str(w.pk) for w in works)}
        if row['evaluation'] and works:
            # Un lot MESURÉ se répète (« Répéter le lot… ») et garde chaque passage comme version :
            # le geste lit ici la limite de versions de son propriétaire (`ROUTE §10.6` 4.5, marche 5)
            # — None quand ses cards n'ont pas de versions (la case ne s'offre pas), 0 sans limite.
            row['kept_versions'] = _kept_versions_of(batch, type(works[0]), kept_limits)
            # Et la borne du nombre de passages, celle que la route ▶ applique (`passes_asked`) : le
            # menu la lit ici au lieu de la recopier.
            from wama.common.utils.process_control import MAX_PASSES
            row['max_passes'] = MAX_PASSES
        row['reference'] = ({'source': references[batch.pk]} if batch.pk in references
                            else None)
        if has_output is not None:
            row['has_success'] = any(s == 'SUCCESS' and has_output(w)
                                     for s, w in zip(statuses, works))
        # Un lot de cards DÉRIVÉES (2026-11-27, Fabien : le lot des pistes séparées doit offrir son
        # ZIP) porte ce qu'elles ont reçu dès leur naissance — ses pistes : son ⬇ est montré sans
        # attendre qu'une card ait réussi (le menu offre alors « les entrées »).
        row['holds_derived'] = any(getattr(w, 'derived_from_id', None) for w in works)
        if extra is not None:
            row.update(extra(batch, items, works) or {})
        row.update(arrangement)
        result.append(row)
    return nest_derived_lots(attach_identities(result))


def _kept_versions_of(batch, work_model, limits: dict):
    """La limite de versions gardées du propriétaire de `batch` (lue une fois par compte et par page),
    None quand les cards de `work_model` ne portent pas de versions."""
    from wama.common.services import revisions
    if not revisions.carries_versions(work_model):
        return None
    if batch.user_id not in limits:
        limits[batch.user_id] = revisions.kept_versions_limit(batch.user)
    return limits[batch.user_id]


def nest_derived_lots(rows):
    """Range sous sa card SOURCE le lot des cards qui en sont dérivées (2026-11-23, décision de
    Fabien du 19/11 : « ses pistes s'affichent sous la card source ») — la FAMILLE : une card seule
    et, dessous, le lot de ses pistes, avec les gestes d'un lot (`derived_cards.family_lot` dit où
    naît ce lot). Une ligne dont TOUTES les cards dérivent d'une même card, elle-même montrée dans
    ces lignes, quitte le niveau supérieur : elle est posée sur la ligne de sa source
    (`item.derived_lots`, que `common/_queue_entry.html` rend sous la card) et porte `derived_of`.
    Rend les lignes du niveau supérieur, dans leur ordre.

    À TOUTE PROFONDEUR (2026-11-24) : la source peut être seule, la fille d'un lot, ou elle-même
    une card d'un lot dérivé (les plans d'une séquence, sous une séquence rangée sous son film) —
    la relation n'a pas de profondeur (`derived_from` pointe une card, qui peut dériver d'une
    autre), l'affichage non plus. Jusque-là seule une card montrée SEULE portait ses dérivées.

    Reste au niveau supérieur, comme une entrée de file ordinaire : un lot dont la source n'est
    pas sur la page (retirée, non partagée), un lot de cards venues de sources différentes, et
    toute ligne prise dans une BOUCLE de dérivation (une donnée abîmée ne fait pas disparaître
    des cards)."""
    hosts = {}
    for row in rows:
        # Loin de sa source, une card dérivée se nomme par ce qu'elle en est (`card_label_of`).
        members = [getattr(it, 'elem', it) for it in row.get('items') or ()]
        mates = {getattr(e, 'pk', None) for e in members}
        for it, elem in zip(row.get('items') or (), members):
            if getattr(elem, 'derived_from_id', None):
                label = card_label_of(elem, link=it, lot_mates=mates)
                if label:
                    it.card_label = label
        if row.get('obj') is None:
            continue
        for item in row.get('items') or ():
            pk = getattr(getattr(item, 'elem', item), 'pk', None)
            if pk is not None:
                hosts[pk] = (row, item)
    # Où chaque ligne SERAIT rangée : la ligne et la card de sa source unique, si elle est montrée.
    above = {}
    for row in rows:
        elems = [e for e in (getattr(it, 'elem', it) for it in row.get('items') or ())
                 if e is not None]
        sources = {getattr(e, 'derived_from_id', None) for e in elems}
        host = hosts.get(next(iter(sources))) if len(sources) == 1 else None
        if host is not None and host[0] is not row:
            above[id(row)] = (host, next(iter(sources)))
    top = []
    for row in rows:
        # Remonter la lignée : elle doit finir sur une ligne du niveau supérieur, jamais revenir.
        seen, cursor = {id(row)}, above.get(id(row))
        while cursor is not None and id(cursor[0][0]) not in seen:
            seen.add(id(cursor[0][0]))
            cursor = above.get(id(cursor[0][0]))
        if id(row) not in above or cursor is not None:
            top.append(row)
            continue
        (_, item), source = above[id(row)]
        row['derived_of'] = source
        item.derived_lots = getattr(item, 'derived_lots', []) + [row]
        # La source DIT ses cards dérivées : la décoration de la page (`decorate_cards`) les atteint
        # par elle — les vues ne décorent que les lignes du niveau supérieur rendues ici.
        host = getattr(item, 'elem', item)
        if host is not None:
            host.derived_elements = list(getattr(host, 'derived_elements', None) or ()) + [
                e for e in (getattr(it, 'elem', it) for it in row.get('items') or ()) if e is not None]
    return top


def card_label_of(element, link=None, lot_mates=None) -> str:
    """Le NOM qu'une card porte dans la file — UNE règle pour la file (`nest_derived_lots`) et pour
    la card redemandée au serveur (`item_views.make_card_view`) : le nom de sa ligne de lot
    (`output_filename`, que seules certaines apps portent), SAUF pour une card dérivée rangée loin
    de sa source — elle se nomme alors par ce qu'elle en est (`DerivedCardMixin.derived_label` :
    « Piano »), sans redire le nom du morceau (2026-11-23, Fabien : « identifier les pistes par
    instrument »). Dans le même lot que sa source (les familles nées avant cette date), elle garde
    le nom de sa ligne : rien ne la rattache à l'écran à sa source. Son nom de FICHIER ne change
    jamais. `link` : sa ligne quand on l'a déjà ; `lot_mates` : les clés des cards de son lot
    quand on les a déjà — sinon les deux se lisent en base."""
    label = getattr(element, 'derived_label', '') or ''
    source_pk = getattr(element, 'derived_from_id', None)
    if label and source_pk:
        if lot_mates is None:
            lot, source_lot = batch_of(element), batch_of(getattr(element, 'derived_from', None))
            together = lot is not None and source_lot is not None and lot.pk == source_lot.pk
        else:
            together = source_pk in lot_mates
        if not together:
            return label
    if link is None:
        link = link_row_of(element)
    return getattr(link, 'output_filename', '') or ''


def attach_identities(rows):
    """Pose `identity` sur chaque ligne de file d'un lot de PLUSIEURS cards (2026-10-19) : son
    titre — nom donné, entrée commune, origine — et ce qui varie d'une card à l'autre, lus en DEUX
    requêtes pour toute la page (`common/services/batch_identity.py`). Un lot d'une card s'affiche
    en card seule : pas d'en-tête, pas d'identité. Les éléments d'une ligne sont `item.elem` (forme
    à liaison, alias posé par `build_batches_list`) ou la ligne elle-même (forme à FK directe : le
    converter, l'index généré). Appelée par TOUS les constructeurs de file ; rend `rows`."""
    shown = [r for r in rows if r.get('obj') is not None and getattr(r['obj'], 'total', None) != 1]
    if not shown:
        return rows
    from wama.common.services.batch_identity import identify
    try:
        pairs = [(r['obj'], [e for e in (getattr(it, 'elem', it) for it in r['items']) if e])
                 for r in shown]
        for r, ident in zip(shown, identify(pairs)):
            r['identity'] = ident
    except Exception:
        logger.warning('[batch] identité des lots impossible', exc_info=True)
    return rows


def batches_by_domain(app, rows):
    """`{domaine: [lignes de file]}` — les lots d'une page rangés PAR DOMAINE, une clé par domaine
    que l'app déclare, dans l'ordre de sa déclaration (une liste vide pour un domaine sans lot) ;
    `{}` pour une app sans domaine : sa file est une.

    La règle est celle de la card (`app_modes.element_domain_or_first`), lue sur le PREMIER élément
    du lot : un lot ne mêle pas les natures (`group_key` de la fabrique de manipulation). Un lot
    sans élément va au premier domaine, comme une card que rien ne désigne. Les lignes gardent
    l'ordre reçu : trier et filtrer la file (`apply_queue_sort_filter`) AVANT de la ranger.

    Écrite le 2026-11-15 (`ROUTE §11 #42` ⑦ b) : l'anonymizer et l'imager l'écrivaient chacun dans
    leur vue de page, sous deux formes (le premier média du lot ; le champ `domain` du lot, posé
    à la création depuis la même règle) — rien de commun à faire lire à la page générée."""
    from wama.common.utils.app_modes import element_domain_or_first, get_domains
    ids = [d.get('id') for d in get_domains(app)]
    if not ids:
        return {}
    out = {d: [] for d in ids}
    for row in rows:
        first = next((e for e in (getattr(it, 'elem', it) for it in row['items']) if e), None)
        found = element_domain_or_first(first) if first is not None else None
        out[found if found in out else ids[0]].append(row)
    return out


# ─────────────────────────────────────────────────────────────────────────────
# Modèle de LOT d'une app — DÉRIVÉ, jamais déclaré
# ─────────────────────────────────────────────────────────────────────────────
def batch_model_for(element_model):
    """Modèle de LOT associé à un modèle d'ÉLÉMENT, ou None si indécidable.

    DÉRIVÉ des métadonnées Django, pas déclaré : rien à maintenir, rien qu'une app puisse
    oublier d'inscrire, toute app future couverte sans geste. C'est aussi la doctrine du
    dépôt — le substrat ne cite jamais ses producteurs.

    LA CONVENTION SUR LAQUELLE ON S'APPUIE EST LUE, PAS INVENTÉE : le rattachement à un lot
    est une FK nommée `batch`, de `related_name='items'`. Uniforme sur les 9 modèles du
    dépôt, et surtout **déjà consommée par le commun** — `build_batches_list(items_related=
    'items')` en fait son défaut. S'appuyer dessus, c'est lire une règle existante.
    ⚠ Ce qu'il ne FAUT PAS faire, et qui était ma première version : deviner sur le NOM DE
    CLASSE. `ComposerBatch`, `BatchAnonymizer`, `GenerationBatch`, `BatchReadingItemLink` ne
    suivent pas la même graphie — une règle sur le nom de classe serait fausse dès la 4ᵉ app.
    ⚠ Ni se contenter de « une FK vers un modèle de la même app » : `ConversionJob` en a DEUX
    (`profile` → ConversionProfile, `batch` → ConversionBatch), et l'accesseur rendait None.

    Deux formes coexistent, mesurées sur les 12 surfaces enregistrées (2026-08-24) — c'est la
    seule raison pour laquelle cette fonction n'est pas une ligne :
      • FK DIRECTE (converter, converter_01) : Élément.batch → Lot ;
      • via un modèle de LIAISON (10/12)     : Élément ← BatchXItem.batch → Lot.

    AMBIGU ou introuvable = None, jamais un choix arbitraire : un appelant qui reçoit None
    sait qu'il ne sait pas, là où un mauvais modèle ferait supprimer les mauvaises lignes.
    """
    if element_model is None:
        return None

    def _fk_batch(modele):
        """Cible de la FK de rattachement (`batch`) de ce modèle, ou None."""
        for f in modele._meta.get_fields():
            if getattr(f, 'many_to_one', False) and f.name == 'batch':
                return f.related_model
        return None

    # Forme B — l'élément porte lui-même son rattachement.
    direct = _fk_batch(element_model)
    if direct is not None:
        return direct

    # Forme A — un modèle de LIAISON référence l'élément et porte le rattachement.
    candidats = set()
    for rel in element_model._meta.related_objects:
        cible = _fk_batch(rel.related_model)
        if cible is not None and cible is not element_model:
            candidats.add(cible)
    return next(iter(candidats)) if len(candidats) == 1 else None


def batch_of(element):
    """Le LOT (instance) auquel cet élément appartient, ou None s'il n'en a pas.

    Jumeau d'INSTANCE de `batch_model_for`, et même dérivation : les deux formes de
    rattachement du dépôt, dans le même ordre.
      • FK DIRECTE  : `element.batch` (converter, converter_01) ;
      • par LIAISON : `element.<liaison>.batch` — le reverse est un OneToOne nommé
        `batch_item` sur les 10 apps qui l'utilisent (`queue_manipulation` s'appuie déjà
        dessus), mais on ne le NOMME pas en dur : on cherche le reverse one-to-one dont le
        modèle porte une FK `batch`. Une 13ᵉ app qui nommerait autrement son reverse est
        couverte sans geste.

    ⚠ Écrit le 2026-09-08 pour le PARTAGE. `PROFILES_PERMISSIONS §7.4bis` l'exige noir sur
    blanc : « une card partagée sans son batch **n'apparaît pas** » — la file est construite à
    partir des LOTS. Partager une card sans propager au lot produirait donc un partage
    silencieusement inopérant : le destinataire ne verrait rien, et rien ne le dirait.
    """
    if element is None:
        return None
    direct = getattr(element, 'batch', None)
    if direct is not None:
        return direct
    link = link_row_of(element)
    return getattr(link, 'batch', None) if link is not None else None


def prefetch_batches(elements) -> None:
    """Le jumeau EN MASSE de `batch_of` : charge en une requête par modèle la ligne de liaison et
    le lot de `elements` (mêmes deux formes de rattachement, même règle de liaison que
    `link_row_of`), pour que `batch_of` les lise ensuite sans requête par élément. Ajouté le
    2026-12-20 (revérification) : lire l'activation d'une file de 500 cards coûtait deux requêtes
    par card. Un modèle sans lot n'est pas touché."""
    from collections import defaultdict

    from django.db.models import prefetch_related_objects

    by_model = defaultdict(list)
    for element in elements or ():
        if element is not None and getattr(element, 'pk', None) is not None:
            by_model[type(element)].append(element)
    for model, group in by_model.items():
        lookups = []
        if any(getattr(f, 'many_to_one', False) and f.name == 'batch' for f in model._meta.get_fields()):
            lookups.append('batch')
        for f in model._meta.related_objects:
            if getattr(f, 'one_to_one', False) and any(
                    getattr(x, 'many_to_one', False) and x.name == 'batch'
                    for x in f.related_model._meta.get_fields()):
                lookups.append(f'{f.get_accessor_name()}__batch')
        if lookups:
            prefetch_related_objects(group, *lookups)


def _element_link(member_model, element_model) -> str:
    """La relation d'une LIGNE de lot vers son élément (forme par liaison) : `many_to_one` ou
    `one_to_one` non auto-créée qui vise exactement `element_model` ; '' sans elle."""
    return next((f.name for f in member_model._meta.get_fields()
                 if (getattr(f, 'many_to_one', False) or getattr(f, 'one_to_one', False))
                 and not getattr(f, 'auto_created', False) and f.related_model is element_model), '')


def numbers_by_lot(lots, element_model) -> dict:
    """`{numéro du lot: {numéros de ses éléments}}` des lots d'une requête `lots`, en UNE requête et sans charger une card :
    pour qui demande ce qu'un lot RANGE, pas ce qu'il montre (`batch_elements`). Un lot vide n'y est pas."""
    link = lots.model._meta.get_field('items')
    member_model, lot_field = link.related_model, link.field.name
    element = 'pk' if issubclass(member_model, element_model) else _element_link(member_model, element_model)
    found: dict = {}
    for lot, pk in (member_model._default_manager.filter(**{f'{lot_field}__in': lots})
                    .values_list(f'{lot_field}_id', element) if element else ()):
        if pk is not None:
            found.setdefault(lot, set()).add(pk)
    return found


def prefetch_elements(lots, element_model, skip=()) -> None:
    """Le jumeau EN MASSE de `batch_elements` : charge en une requête les éléments de `lots` (d'un même
    modèle), que `batch_elements` lit ensuite dans leur cache. `skip` : les champs de l'élément que
    l'appelant ne lit pas (un résultat volumineux), laissés en base — y toucher coûte une requête."""
    from django.db.models import Prefetch, prefetch_related_objects
    lots = list(lots or ())
    manager = getattr(lots[0], 'items', None) if lots else None
    if manager is None:
        return
    member_model = manager.model
    if issubclass(member_model, element_model):
        rows = member_model._default_manager.defer(*skip)
    else:
        link = _element_link(member_model, element_model)
        if not link:
            return
        rows = member_model._default_manager.select_related(link).defer(*(f'{link}__{name}' for name in skip))
    prefetch_related_objects(lots, Prefetch('items', queryset=rows))


def link_row_of(element):
    """La LIGNE qui rattache `element` à son lot : la ligne de liaison (forme par liaison, qui
    porte ses propres champs — `output_filename` du synthesizer et du composer), l'élément
    lui-même en FK directe, ou None. La `batch_link` que `batch_elements` pose sur chaque
    élément lu, pour UN élément."""
    if element is None:
        return None
    if getattr(element, 'batch', None) is not None:
        return element
    for f in element._meta.related_objects:
        if not getattr(f, 'one_to_one', False):
            continue
        modele = f.related_model
        if not any(getattr(x, 'many_to_one', False) and x.name == 'batch'
                   for x in modele._meta.get_fields()):
            continue
        liaison = getattr(element, f.get_accessor_name(), None)
        if liaison is not None:
            return liaison
    return None


def leave_batch(element):
    """Sort `element` de son lot SANS l'en recréer un — il redevient orphelin, et la file de son
    (nouveau) propriétaire l'enveloppera dans son propre lot au prochain affichage
    (`auto_wrap_orphans`, les 10 apps). Le lot quitté est recalé, et supprimé s'il est vide.

    Écrit le 2026-10-01 pour « Transférer à… » (`common/services/card_transfer.py`) : la card change
    de propriétaire, le lot reste à l'ancien. Mêmes deux formes que `batch_of` :
      • par LIAISON : la ligne de liaison est supprimée (le signal `batch_sync` recale le total et
        supprime le lot vidé) ;
      • FK DIRECTE : la FK est vidée, le total recalé ici (pas de signal en forme directe —
        `queue_manipulation.make_queue_manipulation_views_direct`).
    Rend le lot quitté (ou None)."""
    lot = batch_of(element)
    if lot is None:
        return None
    from wama.common.services.protection import keep_on_leaving
    keep_on_leaving([element], type(lot))                     # sortir d'un lot protégé ne lève rien
    if getattr(element, 'batch_id', None) == lot.pk:          # FK DIRECTE
        element.batch = None
        element.save(update_fields=['batch'])
        n = lot.items.count()
        if n == 0:
            lot.delete()
        elif getattr(lot, 'total', n) != n:
            lot.total = n
            lot.save(update_fields=['total'])
        return lot
    for f in element._meta.related_objects:                   # par LIAISON
        if not getattr(f, 'one_to_one', False):
            continue
        link = getattr(element, f.get_accessor_name(), None)
        if link is not None and getattr(link, 'batch_id', None) == lot.pk:
            link.delete()
            break
    return lot


def _order_field(member_model, direct: bool):
    """Le champ d'ORDRE des lignes d'un lot : `batch_row_index` sur l'élément en FK directe,
    `row_index` sur la ligne de liaison — None si le modèle n'en porte pas."""
    fields = {f.name for f in member_model._meta.get_fields()}
    name = 'batch_row_index' if direct else 'row_index'
    return name if name in fields else None


def set_batch_order(lot, element_model, ordered_ids) -> int:
    """Range les éléments `ordered_ids` du lot dans CET ordre : leur ligne reçoit 0, 1, 2… — les
    autres lignes ne bougent pas. Les deux formes de rattachement, par la ligne que
    `batch_elements` pose sur chaque élément (`batch_link`). Un id hors du lot est ignoré. Rend le
    nombre de lignes rangées.

    Né le 2026-11-08 de deux copies du même geste — la vue `reorder` de chaque fabrique de
    `queue_manipulation` (glisser-déposer dans un lot) — au moment d'en écrire une troisième : le
    Reader range seul les pages d'une partition par le numéro de page LU (décision de Fabien)."""
    links = {e.pk: e.batch_link for e in batch_elements(lot, element_model)}
    done = 0
    for index, pk in enumerate(ordered_ids):
        link = links.get(pk)
        field = (_order_field(type(link), isinstance(link, element_model))
                 if link is not None else None)
        if field:
            type(link).objects.filter(pk=link.pk).update(**{field: index})
            done += 1
    return done


def batch_elements(lot, element_model, *, light=False):
    """Les ÉLÉMENTS d'un lot, DANS L'ORDRE DES LIGNES — le pendant DESCENDANT de `batch_of`.

    `lot.items` est uniforme sur les deux formes du dépôt (mesuré : le converter, seule app à FK
    directe, nomme AUSSI son `related_name='items'`). Ce que `items` CONTIENT diffère :
      • FK DIRECTE  : les éléments eux-mêmes, ordonnés par `batch_row_index` ;
      • par LIAISON : des objets de liaison ordonnés par `row_index`, qui portent l'élément sur
        une autre relation (chargée en une requête : `select_related`).
    L'ordre est GARANTI ici (2026-09-22) : jusque-là la fonction rendait l'ordre par défaut du
    modèle, et les vues GÉNÉRÉES avaient réécrit leur propre lecture ordonnée du lot
    (`_batch_elements`) — un chemin parallèle, retiré au profit de celle-ci. Les vues des apps
    réelles écrivent encore `batch.items.select_related(fk).order_by('row_index')` à la main :
    même geste, à porter dessus au fil des passes.

    ⚠ `element_model` est EXIGÉ, et ce n'est pas de la paresse. Ma première version le devinait
    en suivant « la première relation sortante qui n'est pas `batch` » : sur la forme à FK
    directe, `ConversionJob` porte aussi `user` — elle rendait donc l'UTILISATEUR comme élément.
    Le modèle attendu est une donnée que l'appelant POSSÈDE (il l'a résolu par
    `PreviewRegistry`), la deviner était un choix arbitraire déguisé en dérivation.
    *Quand une dérivation doit trancher entre deux relations plausibles, c'est qu'il manque une
    donnée à l'entrée.*

    ⚠ Écrit le 2026-09-08 pour le PARTAGE D'UN LOT (question de Fabien : « est-ce que le partage
    fonctionne pour les batch ? »). La symétrie est une EXIGENCE, pas une élégance : un lot
    partagé dont les éléments restent privés se montre au destinataire… VIDE. C'est le miroir
    exact du défaut que `batch_of` évite dans l'autre sens.
    (Nommée `elements_du_lot` jusqu'au 2026-09-22 — un identifiant de code se nomme en anglais.)

    `light` : sans les champs lourds du modèle (`without_heavy_fields`), pour qui NOMME les cards d'un lot
    sans lire leur résultat.
    """
    if lot is None or element_model is None:
        return []
    manager = getattr(lot, 'items', None)
    if manager is None:
        return []
    member_model = manager.model
    direct = issubclass(member_model, element_model)      # les membres SONT les éléments
    row_field = _order_field(member_model, direct)
    element_field = '' if direct else _element_link(member_model, element_model)
    if not direct and not element_field:
        return []
    # Un lot PRÉCHARGÉ (`prefetch_related('items__<élément>')`, idiome des vues de liste et de
    # `build_batches_list`) se lit dans son cache : aucune requête de plus — sinon une liste de
    # N lots coûterait N requêtes. Même tri que la requête (sur le cache, comme la file).
    prefetched = (getattr(lot, '_prefetched_objects_cache', None) or {}).get('items')
    if prefetched is not None:
        members = sorted(prefetched, key=lambda m: getattr(m, row_field, 0) or 0) if row_field \
            else list(prefetched)
    else:
        qs = manager.all() if direct else manager.select_related(element_field)
        if light:
            heavy = getattr(element_model, 'QUEUE_DEFERRED_FIELDS', ()) or ()
            qs = qs.defer(*(name if direct else f'{element_field}__{name}' for name in heavy))
        members = list(qs.order_by(row_field) if row_field else qs)
    # Chaque élément rendu porte `batch_link` : la LIGNE du lot qui le porte — la ligne de
    # liaison (qui a ses propres champs : `output_filename` du synthesizer et du composer,
    # `row_index`), ou l'élément lui-même en FK directe. C'est ce qui permet à une vue de lot
    # commune de nommer un fichier d'après la ligne sans connaître la forme du rattachement
    # (2026-09-23 : jusque-là, composer et synthesizer gardaient leur `batch_download` local
    # pour cette seule raison).
    if direct:
        for m in members:
            m.batch_link = m
        return members
    elements = []
    for m in members:
        e = getattr(m, element_field, None)
        if e is not None:
            e.batch_link = m
            elements.append(e)
    return elements


def visible_members(user, lot, elements) -> list:
    """Les éléments d'un lot que `user` peut VOIR — la règle des lectures (`scoping.listable_by`)
    appliquée au CONTENU d'un lot qui n'est pas à lui.

    Défaut trouvé par Fabien le 2026-10-07 : partager UNE fille rend son lot visible (la file se
    construit à partir des lots), et la file, le ZIP et l'état du lot montraient alors TOUTES ses
    cards au destinataire, sœurs privées comprises. Partager une card ne partage qu'elle
    (`WAMA_COLLABORATION §3` règle 4 : c'est partager un LOT qui partage ses cards). Chez le
    propriétaire, rien ne change ; un modèle sans visibilité garde le comportement d'avant."""
    elements = list(elements)
    if (lot is None or not elements
            or getattr(lot, 'user_id', None) == getattr(user, 'pk', None)):
        return elements
    manager = type(elements[0])._default_manager
    if not hasattr(manager, 'visible_to'):
        return elements
    from wama.common.utils.scoping import listable_by
    seen = set(listable_by(manager.filter(pk__in=[e.pk for e in elements]), user)
               .values_list('pk', flat=True))
    return [e for e in elements if e.pk in seen]


# ─────────────────────────────────────────────────────────────────────────────
# Position d'un élément dans la file — pour les rendus HORS de la page d'index
# ─────────────────────────────────────────────────────────────────────────────

def is_batch_child(element):
    """L'élément s'affiche-t-il comme FILLE d'un lot (lot de plusieurs cards) ?

    C'est la valeur `in_batch` que reçoivent les cards d'app. Au rendu de la file,
    `common/_queue_entry.html` la pose d'après `is_unitary` — c'est une propriété de la
    POSITION dans la file, pas de l'app. Mais les vues `card_html`, qui rendent une card
    SEULE (rafraîchissement, suppression sans rechargement de la page), la recalculaient
    chacune à la main. Mesuré le 2026-09-15 sur les 11 vues : cinq variantes, dont une
    fausse (`.exists()` de l'enhancer — un lot unitaire rendait une card de fille) et quatre
    absentes (converter, synthesizer, avatarizer, imager — la fille rafraîchie perdait son
    apparence de fille). Même décision que le gabarit : un lot existe et n'est pas unitaire.
    """
    batch = batch_of(element)
    return bool(batch is not None and not batch.is_unitary)


def batch_snapshot(element):
    """Référence `(modèle de lot, id)` du lot de l'élément, ou None — à relever AVANT sa suppression.

    Après, la liaison est partie avec l'élément (cascade) et `batch_of` ne trouverait plus
    rien. On garde une RÉFÉRENCE et non l'instance : sur la forme à FK directe, l'instance est
    celle-là même que le signal `batch_sync` supprime quand le lot se vide — sa clé primaire
    passe alors à None et elle ne désigne plus rien.
    """
    batch = batch_of(element)
    return None if batch is None else (type(batch), batch.pk)


def batch_state(snapshot, element_model):
    """État du lot APRÈS le retrait d'un élément — ce que la brique `queue-actions.js` affiche.

    Rend None si l'élément n'était dans aucun lot, sinon ``{'id', 'total', **status_counts}``.
    ``total == 0`` : le lot a disparu (`batch_sync` supprime un lot vidé) ; ``1`` : il
    redevient une card simple ; au-delà, la card mère change ses compteurs.

    Remplace le drapeau `batch_changed` (2026-09-15) : il ne disait que « il y avait un lot »,
    et la brique ne savait qu'en faire une chose — recharger la page, ce qui ramène
    l'utilisateur en haut de la file. Le serveur dit maintenant CE QUE DEVIENT le lot, et la
    brique met la file à jour sans rechargement de la page.
    """
    if snapshot is None:
        return None
    batch_model, batch_id = snapshot
    batch = batch_model.objects.filter(pk=batch_id).first()
    if batch is None:
        return {'id': batch_id, 'total': 0}
    return {'id': batch_id, 'total': batch.total,
            **status_counts(batch_elements(batch, element_model))}


def batch_model_for_app(app_name):
    """Idem depuis une CLÉ du registre (`'enhancer'`, `'enhancer.audio'`…).

    Passe par `PreviewRegistry`, déjà l'annuaire surface → modèle d'élément du dépôt
    (manifestes, grille de conformité, scénarios nocturnes le lisent). ⚠ La clé est celle du
    DOMAINE et non l'app Django seule : l'enhancer en expose deux (`enhancer` et
    `enhancer.audio`), avec deux modèles d'élément et deux modèles de lot distincts.
    """
    from wama.common.utils.preview_registry import PreviewRegistry
    return batch_model_for(PreviewRegistry.get_model(app_name))


def surface_for_batch_model(batch_model):
    """Le sens inverse de `batch_model_for_app` : la SURFACE dont ce modèle est le lot, ou None.
    Pour qui ne tient que le LOT (calendrier, page des partages) et doit lire ses éléments
    (`batch_elements` exige leur modèle). Même annuaire, parcouru dans l'ordre des surfaces."""
    from wama.common.utils.preview_registry import PreviewRegistry
    for surface in sorted(PreviewRegistry.list_registered()):
        if batch_model_for(PreviewRegistry.get_model(surface)) is batch_model:
            return surface
    return None
