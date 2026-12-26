"""La FILIATION — ce qui est issu de quoi, une lecture pour tout WAMA (`ROUTE §10.7.17`).

Décision de Fabien du 2026-12-26 (« une seule table, ta proposition me convient ») : chaque geste
qui produit un élément depuis un autre ÉCRIT le lien (`record`), dans une seule table
(`LineageLink`) ; une seule brique le LIT (`issued_from`, `origins`). L'adresse d'un élément est
celle des tables communes (`process_runs.address` : `app`, `object_type`, `object_id`) ; un fichier
se désigne par son chemin (`source_path`, relatif à `media/` ou `mounts/<id>/…`).

Marche ① : les documents du RAG (`memory.index`) — l'élément versé, le fichier, la page, le texte
saisi ou téléversé, et le texte qu'une card a gardé à son dépôt. C'est ce qui tranche les deux
points restés ouverts de `WAMA_MEMORY §7ter` : (a) l'effacement suit le lien quel que soit le
propriétaire courant de la card (une cession ne le coupe plus) ; (b) un document tiré de plusieurs
gestes ne part qu'avec sa DERNIÈRE origine vivante (`still_issued`).

Marche ② (2026-12-26) : les écrivains de FICHIERS — l'entrée d'une card (projection de ses traces de
provenance, `utils/provenance.py`), l'asset rangé dans la médiathèque, le fichier qu'une card libère
(un issu-FICHIER, `derived_path`), ce que WAMA tire d'un média pour son aperçu (copie de lecture, onde,
pistes, relevés : `video_compat.note_derived`) ; les liens SUIVENT un fichier déplacé (`follow`, appelé par
`file_references.repoint`) ; et la VUE DE FILIATION d'un fichier (`of_file`), que lisent la fenêtre
« Informations » du gestionnaire et l'outil `inspect_user_file`. Les écritures d'avant la marche
(traces, `UserAsset.source_app`, `ReleasedFile.origin`) se lisent là où elles sont quand aucun lien
ne les double encore : le lecteur d'abord, les tables ensuite (`ROUTE §10.7.11`).

Marche ③ (2026-12-26) : les CARDS. Une card née d'une autre l'écrit à sa naissance, en UN lieu
(`card_born`, appelé par `queue_duplication.duplicate_instance`, la seule fabrique d'une copie) : copie ⧉,
partie, variation, extrait. L'entrée qu'un « Envoyer vers » remplit nomme la CARD dont elle est le
résultat, et plus seulement un chemin (`card_of_output`) ; une card qu'un run du Studio crée le nomme.
La vue d'une card (`of_card`) : son menu « … », et l'outil `get_item_detail`.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: Une adresse web peut être longue ; la contrainte d'unicité indexe le chemin.
PATH_MAX = 1000


def address(obj) -> dict:
    """L'adresse d'un élément — celle de `process_runs.address`, la convention commune
    (`ROUTE §10.7.11`)."""
    from wama.common.services.process_runs import address as element_address
    return element_address(obj)


def _side(prefix, obj) -> dict:
    if obj is None:
        return {f'{prefix}_app': '', f'{prefix}_object_type': '', f'{prefix}_object_id': ''}
    where = address(obj)
    return {f'{prefix}_app': where['app'], f'{prefix}_object_type': where['object_type'],
            f'{prefix}_object_id': where['object_id']}


def record(derived, *, relation, source=None, path='', derived_path='', gesture='', user=None):
    """Écrit « `derived` (un élément) ou `derived_path` (un fichier) est issu de `source` (un
    élément) et/ou de `path` » — au geste, dans la transaction de l'appelant. Le même geste refait ne
    pose pas un second lien. Rend le lien."""
    from wama.common.models import LineageLink
    link, _ = LineageLink.objects.get_or_create(
        **_side('source', source), source_path=str(path or '')[:PATH_MAX],
        **_side('derived', derived), derived_path=_norm(derived_path), relation=relation,
        defaults={'gesture': gesture[:64], 'user': user})
    return link


def _norm(path) -> str:
    return str(path or '').replace('\\', '/').strip().lstrip('/')[:PATH_MAX]


def replace_sources(derived, relation, wanted, *, user=None, card_of=None) -> None:
    """Les liens `relation` de `derived` deviennent EXACTEMENT `wanted` (`{(chemin, geste)}`) : une
    écriture qui se remplace (la trace d'une entrée, `record_provenance`) emporte son ancien lien. Un
    chemin déjà lié garde son lien. `card_of(chemin, geste)` : la card dont ce fichier est le résultat,
    ou None — demandée pour un chemin NEUF seulement (elle se cherche)."""
    from wama.common.models import LineageLink
    if derived is None or derived.pk is None:
        return
    paths = {str(path)[:PATH_MAX]: gesture for path, gesture in wanted if path}
    current = LineageLink.objects.filter(**_side('derived', derived), relation=relation)
    current.exclude(source_path__in=list(paths)).delete()
    held = set(current.values_list('source_path', flat=True))
    for path, gesture in paths.items():
        if path not in held:
            record(derived, relation=relation, path=path, gesture=gesture, user=user,
                   source=card_of(path, gesture) if card_of is not None else None)


def card_of_output(path, user):
    """La card dont le fichier `path` est le RÉSULTAT, parmi celles que `user` voit, ou None : le
    fichier rendu pour un envoi dit la sienne par son lien (`send_to.render_for_sending`) ; une sortie
    déclarée se retrouve par `send_to.item_for_output_path`."""
    from wama.common.models import LineageLink
    from wama.common.services.send_to import item_for_output_path
    link = LineageLink.objects.filter(derived_path=_norm(path),
                                      relation=LineageLink.RELATION_OUTPUT).order_by('-pk').first()
    if link is not None:
        return _element(link.source_app, link.source_object_type, link.source_object_id)
    return item_for_output_path(user, path, visible=True)[1]


def _cut_relation(card) -> str:
    """La relation d'une card DÉCOUPÉE d'une autre, lue sur son rôle (`derived_cards.role_kind`)."""
    from wama.common.models import LineageLink
    from wama.common.utils import derived_cards
    return {derived_cards.SEGMENT: LineageLink.RELATION_EXTRACT,
            derived_cards.VARIATION: LineageLink.RELATION_VARIATION}.get(
        derived_cards.role_kind(getattr(card, 'derived_role', '')), LineageLink.RELATION_PART)


def card_born(card, source, *, relation='', user=None) -> None:
    """`card` vient de naître de `source` (`queue_duplication.duplicate_instance`). Rangée SOUS une card
    (`derived_from`), elle en est la partie, la variation ou l'extrait, selon son rôle ; née d'une AUTRE
    card que ce parent, elle en est aussi la copie — `relation` quand le geste dit mieux (un extrait
    devenu card unitaire)."""
    from wama.common.models import LineageLink
    parent = getattr(card, 'derived_from', None)
    if parent is not None:
        record(card, relation=_cut_relation(card), source=parent, gesture='card.derive', user=user)
    if parent is None or parent.pk != source.pk:
        record(card, relation=relation or LineageLink.RELATION_COPY, source=source,
               gesture='card.duplicate', user=user)


def _of_model(qs, model, prefix):
    meta = model._meta
    return qs.filter(**{f'{prefix}_app': meta.app_label, f'{prefix}_object_type': meta.object_name})


def issued_from(instances=(), paths=(), *, model=None):
    """Les liens dont la SOURCE est l'un de ces éléments ou l'un de ces fichiers — ce qui en est
    issu. `model` : seulement les issus de ce modèle (les documents du RAG)."""
    from django.db.models import Q

    from wama.common.models import LineageLink
    where = Q(pk__in=[])
    for obj in instances:
        if obj is not None and obj.pk is not None:
            where |= Q(**_side('source', obj))
    refs = sorted({str(p) for p in paths if p})
    if refs:
        where |= Q(source_path__in=refs)
    qs = LineageLink.objects.filter(where)
    return _of_model(qs, model, 'derived') if model is not None else qs


def origins(derived_model, ids):
    """`{id de l'issu (texte): [liens]}` — d'où vient chacun de ces éléments, en une requête."""
    from wama.common.models import LineageLink
    found = {}
    if not ids:
        return found
    qs = _of_model(LineageLink.objects, derived_model, 'derived').filter(
        derived_object_id__in=[str(i) for i in ids])
    for link in qs:
        found.setdefault(link.derived_object_id, []).append(link)
    return found


def source_alive(link) -> bool:
    """La source de ce lien vit-elle encore ? Un élément se cherche ; une origine sans élément (un
    fichier versé pour lui-même, une page, un texte saisi ou téléversé) est un geste de l'utilisateur
    qui n'a rien d'autre à perdre — elle compte toujours. Un modèle qui n'existe plus : morte."""
    from django.apps import apps
    if not link.source_object_id:
        return True
    try:
        model = apps.get_model(link.source_app, link.source_object_type)
    except LookupError:
        return False
    return model.objects.filter(pk=link.source_object_id).exists()


def still_issued(links, leaving=()) -> list:
    """Parmi `links` (les origines d'UN issu), celles qui le portent encore quand les liens
    `leaving` partent : vivantes et pas sur le départ. Vide = l'issu n'a plus d'origine."""
    gone = {link.pk for link in leaving}
    return [link for link in links if link.pk not in gone and source_alive(link)]


def forget(derived) -> int:
    """L'issu `derived` n'existe plus : ses liens partent (ce qui le désignait ne désigne plus rien)."""
    from wama.common.models import LineageLink
    if derived is None or derived.pk is None:
        return 0
    n, _ = LineageLink.objects.filter(**_side('derived', derived)).delete()
    return n


def forget_files(paths) -> int:
    """Ces fichiers tirés d'un média n'existent plus (`video_compat`) : leurs liens partent."""
    from wama.common.models import LineageLink
    n, _ = LineageLink.objects.filter(derived_path__in=[_norm(p) for p in paths],
                                      relation=LineageLink.RELATION_PREVIEW).delete()
    return n


def follow(old, new, *, folder=False) -> int:
    """Le fichier (ou le dossier) `old` est devenu `new` : les liens qui le désignent — comme source
    ou comme issu — le suivent (`file_references.repoint`, dans sa transaction). Un lien déjà présent
    à l'arrivée n'est pas doublé : celui du départ part. Rend combien de liens ont suivi."""
    from wama.common.models import LineageLink
    old, new = _norm(old), _norm(new)
    if not old or not new or old == new:
        return 0
    moved = 0
    for name in ('source_path', 'derived_path'):
        rows = (LineageLink.objects.filter(**{f'{name}__startswith': old + '/'}) if folder
                else LineageLink.objects.filter(**{name: old}))
        for row in list(rows.values()):
            pk = row.pop('id')
            target = new + row[name][len(old):] if folder else new
            row[name] = target
            same = {k: v for k, v in row.items() if k not in ('gesture', 'user_id', 'created_at')}
            if LineageLink.objects.filter(**same).exists():
                LineageLink.objects.filter(pk=pk).delete()
            else:
                LineageLink.objects.filter(pk=pk).update(**{name: target})
            moved += 1
    return moved


def _forget_document(sender, instance, **kwargs):
    forget(instance)


def _forget_released(sender, instance, **kwargs):
    from wama.common.models import LineageLink
    LineageLink.objects.filter(derived_path=_norm(instance.path),
                               relation=LineageLink.RELATION_RELEASED).delete()


def connect_signals():
    """Un issu qui part emporte ses liens (`CommonConfig.ready`) : un document du RAG — par son
    geste ou en cascade avec son compte —, un asset de la médiathèque, la note d'un fichier libéré
    (repris par une card, supprimé)."""
    from django.db.models.signals import post_delete

    from wama.common.models import RagDocument, ReleasedFile
    from wama.media_library.models import UserAsset
    post_delete.connect(_forget_document, sender=RagDocument, dispatch_uid='lineage_rag_document')
    post_delete.connect(_forget_document, sender=UserAsset, dispatch_uid='lineage_user_asset')
    post_delete.connect(_forget_released, sender=ReleasedFile, dispatch_uid='lineage_released_file')


# --- La VUE DE FILIATION d'un fichier --------------------------------------------------------------

#: Au-delà, la vue s'arrête : un fichier versé dans cent cards ne déroule pas cent lignes.
VIEW_LIMIT = 20


def _element(app, object_type, object_id):
    from django.apps import apps
    try:
        return apps.get_model(app, object_type).objects.filter(pk=object_id).first()
    except (LookupError, ValueError):
        return None


def _label(obj, app='', object_type='', object_id='') -> str:
    """« Synthesizer #12 », « asset « Voix » » — ce qu'une ligne de la vue nomme."""
    from django.apps import apps
    if obj is not None and obj._meta.label == 'media_library.UserAsset':
        return f'asset « {obj.name} »'
    if obj is not None:
        from wama.common.utils.detail_registry import DetailRegistry
        if DetailRegistry.surface_of(type(obj)) is None:
            return f'« {obj} »'
    app = obj._meta.app_label if obj is not None else app
    try:
        name = apps.get_app_config(app).verbose_name
    except LookupError:
        name = object_type or app
    return f'{name} #{obj.pk if obj is not None else object_id}'


def _visible(obj, user) -> bool:
    owner = getattr(obj, 'user_id', None)
    return obj is not None and (owner is None or owner == getattr(user, 'pk', None))


_INPUT_KINDS = {'url': 'Téléchargé depuis', 'mount': 'Copié du dossier connecté',
                'asset': 'Copié de la médiathèque', 'temp': 'Copié du dossier temporaire',
                'app': "Copié d'un fichier de card"}


def _input_text(kind, ref, user) -> str:
    if kind == 'app' and _norm(ref).startswith('users/') \
            and not _norm(ref).startswith(f'users/{getattr(user, "pk", None)}/'):
        return "Copié d'un fichier d'un autre compte"
    return f"{_INPUT_KINDS.get(kind, 'Copié depuis')} : {_place(ref, user)}"


def _place(ref, user) -> str:
    """L'adresse telle que la personne la connaît : un dossier connecté par son NOM (« NAS › son.wav »),
    jamais par son numéro (`mounts/3/…`) ; toute autre adresse telle quelle."""
    from wama.common.services.user_files import is_mount_path
    if not is_mount_path(ref):
        return str(ref)
    from wama.filemanager.models import MountedFolder
    number, _, rest = _norm(ref).split('/', 1)[1].partition('/')
    mount = MountedFolder.objects.filter(user=user, pk=number).first() if number.isdigit() else None
    return f'{mount.name} › {rest}' if mount is not None else str(ref)


def _preview_files(path) -> list:
    """Ce que WAMA a tiré de ce média pour son aperçu, en deux lignes au plus : sa copie de lecture, et
    les données d'aperçu. Les liens, plus les fichiers d'avant eux (le disque les nomme)."""
    from wama.common.models import LineageLink
    from wama.common.utils.video_compat import derived_files
    copies = {*LineageLink.objects.filter(source_path=path, relation=LineageLink.RELATION_PREVIEW)
              .values_list('derived_path', flat=True), *derived_files(path)}
    said = []
    if any(not copy.endswith('.json') for copy in copies):
        said.append("Copie de lecture pour l'aperçu")
    if any(copy.endswith('.json') for copy in copies):
        said.append("Données d'aperçu (onde, pistes automatiques, relevés)")
    return [{'relation': LineageLink.RELATION_PREVIEW, 'text': text} for text in said]


def _unnamed(relation, verb) -> dict:
    """« Copie d'une card d'un autre compte » — on dit le lien, jamais laquelle."""
    return {'relation': relation,
            'text': f"{verb}une card d'un autre compte".replace(' de une ', " d'une ")}


def _line(relation, verb, link, side, user, tail='') -> dict:
    """Une ligne de la vue : l'élément au bout `side` (`source`, `derived`) de `link`, nommé. Une card de
    l'utilisateur porte de quoi l'ouvrir (`url`, `pk`) ; celle d'un autre compte ne se nomme pas ; un
    élément retiré le dit."""
    address = tuple(getattr(link, f'{side}_{name}') for name in ('app', 'object_type', 'object_id'))
    obj = _element(*address)
    if obj is None:
        return {'relation': relation, 'text': f'{verb}{_label(None, *address)} (retirée)'}
    if not _visible(obj, user):
        return _unnamed(relation, verb)
    return _own_line(relation, verb, obj, tail)


def _own_line(relation, verb, obj, tail='') -> dict:
    from wama.common.services.journal import family_queue_url
    from wama.common.utils.detail_registry import DetailRegistry
    line = {'relation': relation, 'text': f'{verb}{_label(obj)}{tail}'}
    surface = DetailRegistry.surface_of(type(obj))
    if surface:
        line.update(surface=surface, pk=obj.pk, url=family_queue_url(surface, type(obj)))
    return line


def of_file(path, user) -> dict:
    """La VUE DE FILIATION de `path` (relatif à `media/`, ou `mounts/<id>/…`), pour `user` :
    `{'origins': [{'relation', 'text'}], 'issued': [...], 'others': n}` — D'OÙ il vient (la source de
    la copie qu'une card en porte, la card d'où un asset a été rangé, la card qui l'a libéré) et CE
    QUI EN EST ISSU (les cards dont l'entrée en a été copiée, ses assets, les documents de son RAG, ce
    que WAMA en a tiré pour l'aperçu).
    `others` : les issus qui appartiennent à d'autres comptes — comptés, jamais nommés. Lit les liens
    de filiation, et les écritures d'avant eux quand aucun lien ne les double (le lecteur d'abord)."""
    from wama.common.models import InputProvenance, LineageLink, ReleasedFile
    from wama.common.utils.file_references import direct_references
    path = _norm(path)
    origins, issued, others = [], [], 0
    if not path or user is None:
        return {'origins': origins, 'issued': issued, 'others': others}
    in_rag = [LineageLink.RELATION_RAG, LineageLink.RELATION_KEPT_TEXT]

    # D'OÙ IL VIENT — ce que disent les éléments qui le portent, et la card qui l'a libéré.
    for ref in direct_references(path)[:VIEW_LIMIT]:
        holder = _element(*ref['label'].split('.', 1), ref['pk'])
        if not _visible(holder, user):
            continue
        links = list(LineageLink.objects.filter(
            **_side('derived', holder),
            relation__in=[LineageLink.RELATION_INPUT, LineageLink.RELATION_ASSET]))
        for link in links:
            if link.relation == LineageLink.RELATION_INPUT and link.source_object_id:
                origins.append(_line(link.relation, 'Résultat de ', link, 'source', user))
            elif link.relation == LineageLink.RELATION_INPUT and link.source_path != path:
                origins.append({'relation': link.relation, 'text': _input_text(
                    link.gesture.partition('.')[2], link.source_path, user)})
            elif link.relation == LineageLink.RELATION_ASSET and link.gesture == 'library.add_connected':
                origins.append({'relation': link.relation,
                                'text': _input_text('mount', link.source_path, user)})
            elif link.relation == LineageLink.RELATION_ASSET:
                source = _element(link.source_app, link.source_object_type, link.source_object_id)
                origins.append({'relation': link.relation, 'text': 'Rangé depuis ' + (
                    _label(source) if source is not None
                    else link.source_path or 'une card retirée')})
        if links:
            continue
        # Écritures d'avant la marche ② : la trace de l'entrée, l'origine de l'asset.
        row = InputProvenance.objects.filter(
            app=holder._meta.app_label, object_type=type(holder).__name__, object_id=holder.pk,
            field=ref['field']).exclude(ref='').exclude(ref=path).first()
        if row is not None:
            origins.append({'relation': LineageLink.RELATION_INPUT,
                            'text': _input_text(row.kind, row.ref, user)})
        if getattr(holder, 'source_app', '') and getattr(holder, 'source_pk', None):
            origins.append({'relation': LineageLink.RELATION_ASSET,
                            'text': f'Rangé depuis {holder.source_app} #{holder.source_pk}'})
    released = list(LineageLink.objects.filter(derived_path=path,
                                               relation=LineageLink.RELATION_RELEASED))
    for link in released:
        source = _element(link.source_app, link.source_object_type, link.source_object_id)
        origins.append({'relation': link.relation, 'text': 'Libéré par ' + (
            _label(source) if source is not None
            else _label(None, link.source_app, link.source_object_type, link.source_object_id)
            + ' (retirée)')})
    if not released:
        row = ReleasedFile.objects.filter(path=path).first()
        if row is not None and row.origin:
            from wama.common.services.released_files import origin_label
            origins.append({'relation': LineageLink.RELATION_RELEASED,
                            'text': f'Libéré par {origin_label(row.origin)}'})
    for link in LineageLink.objects.filter(derived_path=path, relation=LineageLink.RELATION_OUTPUT):
        origins.append(_line(link.relation, 'Résultat de ', link, 'source', user))
    # Deux cards qui portent ce fichier disent la même origine : une ligne.
    origins = list({line['text']: line for line in origins}.values())

    # CE QUI EN EST ISSU — par les liens, puis les traces d'avant eux.
    seen = set()
    aside = [*in_rag, LineageLink.RELATION_PREVIEW]
    for link in issued_from(paths=[path]).exclude(relation__in=aside)[:VIEW_LIMIT]:
        obj = _element(link.derived_app, link.derived_object_type, link.derived_object_id)
        seen.add((link.derived_app, link.derived_object_type, link.derived_object_id))
        if not _visible(obj, user):
            others += obj is not None
            continue
        verb = 'Entrée de ' if link.relation == LineageLink.RELATION_INPUT else 'Rangé en '
        issued.append({'relation': link.relation, 'text': verb + _label(obj)})
    for row in InputProvenance.objects.filter(ref=path).order_by('app', 'object_id')[:VIEW_LIMIT]:
        if (row.app, row.object_type, str(row.object_id)) in seen:
            continue
        if row.user_id != user.pk:
            others += 1
            continue
        issued.append({'relation': LineageLink.RELATION_INPUT,
                       'text': 'Entrée de ' + _label(None, row.app, row.object_type, row.object_id)})
    from wama.common.memory.index import rag_documents_from
    for doc in rag_documents_from(user, [], [path]):
        issued.append({'relation': LineageLink.RELATION_RAG,
                       'text': f"Document de votre RAG : {doc['name']}"})
    issued += _preview_files(path)
    return {'origins': origins, 'issued': issued, 'others': others}


# --- La VUE DE FILIATION d'une card ----------------------------------------------------------------

def of_card(item, user) -> dict:
    """La VUE DE FILIATION d'une card, à la forme de celle d'un fichier (`of_file`) : D'OÙ elle vient (la
    card dont elle est la copie, la partie, la variation ou l'extrait, l'exécution du Studio qui l'a
    produite, celle dont son entrée est le résultat, l'adresse ou le dossier de cette entrée) et CE QUI
    EN EST ISSU (copies, parties, cards qui ont reçu son résultat, assets, documents de votre RAG).
    Les lignes sont celles que `user` peut voir nommées (`_line`) ; `others` : les issus d'autres
    comptes, comptés. Les écritures d'avant les liens (`derived_from`, traces, `UserAsset.source_app`) se
    lisent là où elles sont quand aucun lien ne les double."""
    from wama.common.models import LineageLink as L
    from wama.common.utils.provenance import input_origins
    from_card = {L.RELATION_COPY: 'Copie de ', L.RELATION_PART: 'Partie de ',
                 L.RELATION_VARIATION: 'Variation de ', L.RELATION_EXTRACT: 'Extrait de ',
                 L.RELATION_OUTPUT: 'Produite par '}
    cuts = (L.RELATION_PART, L.RELATION_VARIATION, L.RELATION_EXTRACT)
    origins, issued, others = [], [], 0
    if item is None or item.pk is None or user is None:
        return {'origins': origins, 'issued': issued, 'others': others}

    links = list(L.objects.filter(**_side('derived', item)).order_by('pk'))
    origins += [_line(link.relation, from_card[link.relation], link, 'source', user)
                for link in links if link.relation in from_card]
    parent = getattr(item, 'derived_from', None)
    if parent is not None and not any(link.relation in cuts for link in links):
        relation = _cut_relation(item)
        origins.insert(0, _own_line(relation, from_card[relation], parent) if _visible(parent, user)
                       else _unnamed(relation, from_card[relation]))
    inputs = [link for link in links if link.relation == L.RELATION_INPUT]
    said = [(link.gesture.partition('.')[2], link.source_path, link) for link in inputs]
    if not inputs:
        said = [(row.kind, row.ref, None) for row in input_origins(item)]
    for kind, ref, link in said[:VIEW_LIMIT]:
        if link is not None and link.source_object_id:
            origins.append(_line(L.RELATION_INPUT, 'Son entrée est le résultat de ', link, 'source', user))
        elif not (kind == 'app' and parent is not None):      # une partie : déjà dite par sa card
            text = _input_text(kind, ref, user)
            origins.append({'relation': L.RELATION_INPUT, 'text': f'Son entrée : {text[0].lower()}{text[1:]}'})

    to_card = {L.RELATION_COPY: 'Copie : ', L.RELATION_PART: 'Partie : ', L.RELATION_VARIATION: 'Variation : ',
               L.RELATION_EXTRACT: 'Extrait : ', L.RELATION_INPUT: 'Entrée de ', L.RELATION_ASSET: 'Rangée en '}
    seen = set()

    def told(relation, obj):
        nonlocal others
        if obj is None or (type(obj), obj.pk) in seen:
            return
        seen.add((type(obj), obj.pk))
        if not _visible(obj, user):
            others += 1
            return
        name = getattr(obj, 'derived_label', '') if relation in cuts else ''
        issued.append(_own_line(relation, to_card[relation], obj, f' — {name}' if name else ''))
    for link in issued_from([item]).filter(relation__in=list(to_card)).order_by('pk')[:VIEW_LIMIT]:
        told(link.relation, _element(link.derived_app, link.derived_object_type, link.derived_object_id))
    if hasattr(type(item), 'derived_from'):
        for card in type(item).objects.filter(derived_from=item).order_by('pk')[:VIEW_LIMIT]:
            told(_cut_relation(card), card)
    from wama.common.memory.index import rag_documents_from
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.media_library.services import assets_of_item
    for asset in assets_of_item(user, DetailRegistry.surface_of(type(item)) or '', item.pk):
        told(L.RELATION_ASSET, asset)
    issued += [{'relation': L.RELATION_RAG, 'text': f"Document de votre RAG : {doc['name']}"}
               for doc in rag_documents_from(user, [item])]
    return {'origins': origins, 'issued': issued, 'others': others}
