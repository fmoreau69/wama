"""
Entrée au RAG — un GESTE de l'utilisateur, jamais un balayage. Doc : `WAMA_MEMORY.md §7ter`.

⚠ CORRECTION DE CONCEPTION (2026-08-21). La première version de ce module dérivait ses sources
de `detail_registry` et BALAYAIT les sorties texte de toutes les apps, tous utilisateurs
confondus (`sync_memory --rag`) : 939 fragments écrits sans qu'aucun utilisateur n'ait rien
demandé. Objection de Fabien, fondée : « pour ajouter des médias au RAG c'est une action
spécifique de l'utilisateur ». Le flux voulu est :

    sortie d'app → (si l'utilisateur le veut) médiathèque → (ACTION EXPLICITE) → RAG

Les 939 fragments ont été PURGÉS le jour même — un `RagChunk` est RE-DÉRIVABLE par construction
(§3), la purge est donc sans perte : ce qui doit entrer au RAG y rentrera par le geste. Le
balayage est retiré ; ce module n'offre plus que des gestes UNITAIRES.

ON N'EXTRAIT TOUJOURS RIEN — ce principe-là survit à la correction. `texte` est la sortie déjà
produite par WAMA (OCR du reader, transcription, description…) ou le contenu d'un document déjà
textuel. Cas d'usage nommé par Fabien : un scan de notes manuscrites passe par le reader (OCR),
et c'est CE texte que l'utilisateur ajoute au RAG — où il servira ensuite, par exemple, à
rédiger un compte-rendu depuis une transcription de réunion.

NIVEAUX. Un document entre au RAG à un NIVEAU choisi par l'utilisateur au moment du geste :
  • 'user' (défaut) — mon RAG : privé, visible de moi seul ;
  • 'unit'          — RAG du labo / de l'équipe : visible des membres de l'unité et de ses
                      sous-unités (héritage `OrgUnit.parent`).
  'project' est ANNONCÉ comme niveau suivant (décision Fabien 2026-08-21) ; 'public' viendra en
  dernier. Le niveau EST la visibilité de `ScopedVisibility` — aucun second modèle de scope.
  UNE unité par personne : sa PRINCIPALE (`common.models.profile_org_codes`, décision de Fabien
  du 2026-11-25). Le geste 'unit' y va sans rien demander. Jusque-là la fiche d'annuaire donnait
  plusieurs codes pour une même unité (hérités à côté de celui en vigueur) et le geste exigeait
  d'en NOMMER un.

⚠ ZÉRO APPEL DE MODÈLE ICI (règle §5bis) : le découpage est mécanique, `embedding=NULL`, les
vecteurs viennent par lot via `store.reindex()`.
"""
from __future__ import annotations

import hashlib
import logging
import os

from .store import NIVEAUX_RAG

logger = logging.getLogger(__name__)

#: Taille de découpe, en caractères. ~800 tient largement dans la fenêtre de l'embedder
#: (`embed.NUM_CTX` = 2048 jetons, qui borne sa VRAM : la relever si l'on découpe plus grand) tout en
#: gardant un fragment ASSEZ GRAND pour être compréhensible seul — un fragment trop court se
#: retrouve bien mais ne veut plus rien dire une fois sorti de son contexte.
CHUNK_SIZE = 800

#: Recouvrement entre fragments consécutifs. Sans lui, une phrase coupée en deux devient
#: introuvable : ni l'un ni l'autre des deux fragments ne la contient en entier.
CHUNK_OVERLAP = 120


#: Un niveau du RAG dans la langue de la portée commune (`ScopedVisibility`) : seul « mon RAG »
#: porte un autre nom (`private`).
LEVEL_VISIBILITY = {'user': 'private', 'unit': 'unit', 'project': 'project', 'public': 'public'}


def write_levels() -> tuple:
    """Les niveaux d'ÉCRITURE : ceux du rappel (`store.NIVEAUX_RAG`) dont la portée est offerte aux
    documents par le registre qui les déclare (`share_scopes`, `sharing.instance_registry`) — le
    projet depuis le 2026-12-01 (Fabien : « le niveau projet est juste un niveau parmi les
    niveaux […] c'est le même geste »). Ce qu'un compte peut offrir à chacun (quelle unité, quel
    projet) est la règle commune du partage, vérifiée par `sharing.partager`."""
    from ..models import RagDocument
    from ..services.sharing import instance_registry
    registry = instance_registry(RagDocument)
    if registry is None:                  # registre non chargé : fermer, pas ouvrir
        return ('user', 'unit')
    scopes = registry.share_scopes
    return tuple(level for level in NIVEAUX_RAG if not scopes or LEVEL_VISIBILITY[level] in scopes)

#: D'où vient un document, lu au préfixe de son `source_id` (posé par le geste qui l'a ajouté) —
#: ce que « Mon RAG » et son volet disent. Un préfixe absent d'ici est une clé d'APP (`<app>:<pk>`).
SOURCE_ORIGINS = {'url': 'Page web', 'file': 'Fichier', 'adhoc': 'Texte'}


def citable_ref(source_id, source_ref) -> str:
    """Comment un document du RAG se NOMME là où un autre compte le voit (son ancre, « Mes
    partages », la citation d'un extrait dans le rappel) : sa référence, et pour un FICHIER son
    seul nom — son chemin (`users/<id>/…`) dirait où son auteur range ses fichiers."""
    ref = source_ref or source_id or ''
    return ref.replace('\\', '/').rsplit('/', 1)[-1] if str(source_id or '').startswith('file:') else ref


def parse_level(level):
    """`(niveau, cible)` d'un niveau écrit comme le RAG l'écrit (`user`, `unit`…) ou comme la
    portée commune l'écrit (`private`, `unit:<id>`, `project:<id>` — `sharing.scope_choices`) :
    les deux vocabulaires ne font qu'un. `cible` = l'id de l'unité ou du projet, sinon ''. La
    forme commune se lit par `sharing.scope_parts` ; un niveau vide reste vide (refusé)."""
    from ..services.sharing import scope_parts
    if not (level or '').strip():
        return '', ''
    kind, target = scope_parts(level)
    return ('user' if kind == 'private' else kind), target


def _scope_of(user, level, org_unit=None, project=None):
    """`(visibilité, id d'unité, id de projet, '')`, ou `(None, None, None, raison)` — LA
    traduction d'un niveau du RAG en portée, pour un ajout comme pour un changement de niveau.

    La cible se lit dans cet ordre : celle du niveau (`unit:<id>`), celle du geste (`org_unit` :
    un code ou une unité ; `project` : un id ou un code), sinon la seule possible — l'unité
    principale (`_resolve_unit`), le projet unique. Avec plusieurs projets, WAMA ne choisit pas,
    comme pour les unités. La portée elle-même est vérifiée par `sharing.partager`."""
    from ..models import Project, user_projects
    kind, target = parse_level(level)
    if kind not in write_levels():
        return None, None, None, (f"niveau inconnu ou non ouvert {level!r} — ouverts : "
                                  f"{', '.join(write_levels())}")
    visibility = LEVEL_VISIBILITY[kind]
    if kind == 'unit':
        if target:
            return visibility, target, None, ''
        # Une unité NOMMÉE (son code) ou, sans elle, l'unité principale — la portée est vérifiée
        # par `sharing.partager` : pour le RAG, l'unité principale seule (`share_main_unit_only`).
        unit, reason = _unit_by_code(org_unit) if org_unit else _resolve_unit(user)
        return (visibility, unit.pk, None, '') if unit is not None else (None, None, None, reason)
    if kind == 'project':
        project = target or str(project or '').strip()
        if project:
            found = Project.objects.filter(code=project).values_list('pk', flat=True).first()
            if found is None and not project.isdigit():
                return None, None, None, f"projet inconnu : {project!r}"
            return visibility, None, (found or project), ''
        pids = list(user_projects(user))
        if len(pids) == 1:
            return visibility, None, pids[0], ''
        return None, None, None, ("aucun projet : partager au niveau d'un projet exige d'en être "
                                  "membre" if not pids else
                                  "plusieurs projets : nommer le projet cible")
    return visibility, None, None, ''


def _share(user, document, visibility, unit_id, project_id) -> str:
    """Pose la portée d'UN document par le geste commun (`sharing.partager`) : sa vérification
    (une unité qui couvre le compte, un projet dont il est membre), la mémoire datée du partage,
    les membres d'un projet prévenus. Les fragments suivent (`RagDocument.save`), sans toucher à
    leurs vecteurs. Rend '' ou la raison d'un refus."""
    from ..services.sharing import RefusDePartage, partager
    try:
        partager(user, document, visibility, org_unit_id=unit_id, project_id=project_id)
    except (RefusDePartage, ValueError) as denial:
        return str(denial)
    return ''


def split_text(texte, taille=CHUNK_SIZE, recouvrement=CHUNK_OVERLAP):
    """
    Découpe en fragments qui se recouvrent, en préférant une frontière NATURELLE.

    On cherche la dernière fin de phrase (ou à défaut le dernier espace) avant la limite, plutôt
    que de couper au caractère près : un fragment qui commence au milieu d'un mot pollue son
    propre vecteur, et se relit mal quand on le cite à l'utilisateur.
    """
    texte = (texte or '').strip()
    if not texte:
        return []
    if len(texte) <= taille:
        return [texte]

    fragments, debut = [], 0
    while debut < len(texte):
        fin = min(debut + taille, len(texte))
        if fin < len(texte):
            fenetre = texte[debut:fin]
            coupe = max(fenetre.rfind('. '), fenetre.rfind('.\n'),
                        fenetre.rfind('!\n'), fenetre.rfind('?\n'), fenetre.rfind('\n\n'))
            if coupe < taille // 2:              # frontière trop tôt : on n'ampute pas le fragment
                coupe = fenetre.rfind(' ')
            if coupe > taille // 2:
                fin = debut + coupe + 1
        fragment = texte[debut:fin].strip()
        if fragment:
            fragments.append(fragment)
        if fin >= len(texte):
            break
        debut = max(fin - recouvrement, debut + 1)
    return fragments


def add_to_rag(user, texte, *, source_ref, source_id=None, source_kind='doc',
                   niveau=None, org_unit=None, project=None, origin=None):
    """
    Ajoute UN document au RAG, au niveau choisi par l'utilisateur. Rend un résumé `{...}`.

    C'est LE point d'entrée du RAG — le seul. Les surfaces (bouton « Ajouter au RAG » sur un
    résultat d'app ou un item de médiathèque, future page de gestion) appellent ceci ; aucune
    autre voie d'écriture n'existe.

    Idempotent par `source_id` : re-ajouter le même contenu ne duplique pas ; re-ajouter à un
    AUTRE niveau met à jour la visibilité SANS toucher aux vecteurs (changer la portée d'un
    document ne doit pas coûter un réindex) ; un contenu modifié est redécoupé (vecteurs à
    refaire par `store.reindex()`).

    Le document a son ANCRE (`RagDocument`, 2026-12-01) : la portée s'y pose par le geste commun
    de partage (`_share`), et descend aux fragments. Le `niveau` rendu est le niveau du RAG
    (`user`, `unit`, `project`, `public`), quelle que soit la forme reçue.

    SANS niveau (`niveau` vide — un geste qui n'en choisit pas : le nœud du Studio, un re-ajout), un
    document DÉJÀ au RAG GARDE le sien ; un nouveau entre en privé (2026-12-23 : un re-ajout sans
    niveau rendait privé, en silence, un document partagé à l'unité).

    `origin` : D'OÙ vient le document — `{'source': élément, 'path': fichier ou adresse, 'relation',
    'gesture'}` —, écrit en FILIATION dans la même transaction (`services/lineage.py`, 2026-12-26) :
    c'est ce lien que lisent l'effacement, la confirmation d'une suppression et « source disparue ».
    Un même document versé par deux gestes a deux origines. Absent : aucun lien — le document se lit
    par les règles d'avant la filiation (`_legacy_documents`) ; chaque geste de ce module dit la sienne.
    """
    from django.db import transaction

    from ..models import LineageLink, RagChunk, RagDocument
    from ..services import lineage
    from ..services.sharing import RefusDePartage, _verifier_cible, scope_value
    from .store import content_hash

    texte = (texte or '').strip()
    if user is None:
        return {'erreur': 'utilisateur requis', 'fragments': 0}
    if not texte:
        return {'erreur': 'texte vide', 'fragments': 0}
    # `adhoc:` inclut l'utilisateur : la contrainte d'unicité porte sur (source_kind, source_id,
    # ordinal) GLOBALEMENT — deux utilisateurs ajoutant le même texte collisionneraient sinon.
    source_id = source_id or f'adhoc:{user.pk}:{content_hash(texte)[:12]}'
    chosen = niveau
    if not (chosen or '').strip():
        known = RagDocument.objects.filter(user=user, source_id=source_id).first()
        chosen = scope_value(known) if known is not None else 'user'
    visibility, unit_id, project_id, reason = _scope_of(user, chosen, org_unit, project)
    if visibility is None:
        return {'erreur': reason, 'fragments': 0}
    try:                                     # refuser AVANT d'écrire le moindre fragment
        unit_id, project_id = _verifier_cible(user, visibility, unit_id, project_id)
    except (RefusDePartage, ValueError) as denial:
        return {'erreur': str(denial), 'fragments': 0}
    level = parse_level(chosen)[0]

    fragments = split_text(texte)
    empreintes = [content_hash(f) for f in fragments]

    with transaction.atomic():
        document, _ = RagDocument.objects.get_or_create(
            user=user, source_id=source_id, defaults={'source_ref': source_ref})
        if document.source_ref != source_ref:
            document.source_ref = source_ref
            document.save(update_fields=['source_ref'])
        qs = document.chunks()
        existants = list(qs.order_by('ordinal').values_list('content_hash', flat=True))
        # Contenu modifié : redécoupé. Contenu identique : seul le NIVEAU peut avoir changé —
        # les embeddings existants survivent.
        etat = ('inchangé' if existants == empreintes
                else 'réindexé' if existants else 'indexé')
        if existants != empreintes:
            qs.delete()
            RagChunk.objects.bulk_create([
                RagChunk(
                    content=frag, content_hash=emp,
                    # ⚠ Aucun vecteur ici : `store.reindex()` les calcule par lot, quand la
                    # machine est libre (incident GPU du 2026-08-20, §5bis).
                    embedding=None, embedding_model='',
                    source_kind=source_kind, source_id=source_id, source_ref=source_ref,
                    ordinal=i, user=user, visibility=document.visibility,
                    scope_org_unit_id=document.scope_org_unit_id,
                    scope_project_id=document.scope_project_id)
                for i, (frag, emp) in enumerate(zip(fragments, empreintes))
            ])
        if origin is not None:
            lineage.record(document, relation=origin.get('relation') or LineageLink.RELATION_RAG,
                           source=origin.get('source'), path=origin.get('path', ''),
                           gesture=origin.get('gesture', ''), user=user)
        denial = _share(user, document, visibility, unit_id, project_id)
        if denial:
            transaction.set_rollback(True)
            return {'erreur': denial, 'fragments': 0}
    logger.info('[memory.index] %s : %s fragments au niveau %s (%s)',
                source_id, len(fragments), level, etat)
    return {'source_id': source_id, 'fragments': len(fragments), 'etat': etat, 'niveau': level}


# ── Les gestes des SURFACES : un élément d'app, un fichier ──────────────────────────────
#
# Sortis de la vue `rag_ajouter` le 2026-10-14 (demande de Fabien : ajouter des fichiers au RAG
# depuis le gestionnaire de fichiers ET depuis l'assistant, « en réutilisant l'existant ») :
# l'endpoint et l'outil de l'assistant appellent les MÊMES fonctions, donc les mêmes gardes, les
# mêmes défauts de niveau et les mêmes refus. Les deux finissent dans `add_to_rag`.
# Un refus rend `{'erreur', 'fragments': 0, 'status'}` — `status` est le code HTTP que la vue
# renvoie tel quel.

def _refusal(message, status=400):
    return {'erreur': message, 'fragments': 0, 'status': status}


def gesture_level(user, level, org_unit):
    """`(niveau, unité)` d'un geste : ceux du geste, sinon le RAG PRIVÉ — un partage est un geste,
    jamais un défaut (Fabien, 2026-12-08 : « ok pour Privé par défaut »). Le niveau se choisit au
    geste (`rag_levels`, le sous-menu « Ajouter au RAG ▸ ») ; le défaut du profil
    (`rag_niveau_defaut`) est retiré — 51 profils sur 51 le portaient à `user` le jour même, aucun
    comportement ne change (`REMOVAL_LEDGER R292`).

    L'unité n'a plus de défaut à lire : une personne n'a qu'UNE unité, la principale
    (`profile_org_codes`, 2026-11-25), et `_resolve_unit` la trouve seul."""
    return (level or '').strip() or 'user', (org_unit or '').strip() or None


def item_text(detail):
    """Le texte d'un élément, tel que le schéma canonique l'expose. `(text, origin)`.

    On ne fabrique RIEN : `result_text` (sortie produite par WAMA — OCR, transcription,
    description) puis `source_text` (le document était déjà textuel). Un élément sans texte n'est
    pas indexable, et c'est ce qui data-gate le geste : pas de « Ajouter au RAG » sur une vidéo.
    """
    for key, origin in (('result_text', 'sortie'), ('source_text', 'entrée')):
        v = (detail.get(key) or '').strip()
        if v:
            return v, origin
    return '', ''


def add_item_to_rag(user, app_name, pk, *, level='', org_unit='', project=''):
    """Ajoute au RAG le texte d'un ÉLÉMENT d'app — le geste du menu « … ».

    Générique par construction : `app_name`/`pk` suffisent, le texte vient du schéma canonique
    (`DetailRegistry`). `source_id` = `<app>:<pk>` — stable, donc le geste est IDEMPOTENT
    (re-cliquer ne duplique pas, changer de niveau ne recalcule pas les vecteurs) et « Mon RAG »
    sait remonter à l'élément d'origine."""
    from ..utils.detail_registry import DetailRegistry

    if user is None or not getattr(user, 'is_authenticated', False):
        return _refusal('utilisateur requis', 403)
    entry = DetailRegistry.get(app_name)
    if not entry:
        return _refusal(f"app inconnue : {app_name}", 404)
    instance = entry['model'].objects.filter(pk=pk).first()
    if instance is None:
        return _refusal(f"élément introuvable : {app_name}:{pk}", 404)
    owner = getattr(instance, 'user', None)
    # L'élément d'un collègue ne s'ajoute pas à MON rag : ce serait recopier son contenu sous mon
    # identité, donc contourner le partage par NIVEAU au lieu de l'utiliser. 404 comme un élément
    # absent (2026-12-01) : un 403 confirmait l'existence de l'élément d'un autre.
    from wama.accounts.permissions import is_admin_tier
    if owner is not None and owner != user and not is_admin_tier(user):
        return _refusal(f"élément introuvable : {app_name}:{pk}", 404)

    text, origin = item_text(entry['adapter'](instance) or {})
    if not text:
        return _refusal("cet élément ne porte pas de texte à indexer")
    chosen = bool((level or '').strip())
    level, unit = gesture_level(user, level, org_unit)
    res = add_to_rag(user, text,
                     # Référence CITABLE : c'est elle que le rappel affiche à côté de l'extrait.
                     source_ref=f'{app_name}:{pk}', source_id=f'{app_name}:{pk}',
                     source_kind=app_name, niveau=level if chosen else None, org_unit=unit,
                     project=project, origin={'source': instance, 'gesture': 'rag.item'})
    if res.get('erreur'):
        return _refusal(res['erreur'])
    res['origine'] = origin
    return res


def _document_text(disk_path, name):
    """`(texte, None)` d'un document DÉJÀ TEXTUEL lu sur le disque, ou `(None, refus)` — la règle
    des deux portes qui reçoivent un fichier (le gestionnaire, `add_file_to_rag` ; la card de « Mon
    RAG », `add_upload_to_rag`) : une image, un son, un PDF scanné sont refusés avec la marche à
    suivre, leur texte, c'est une app qui le produit. `name` : le nom que l'utilisateur connaît."""
    from pathlib import Path

    from wama.common.utils.reference_comprehension import TEXT_DOCUMENT_EXTS, read_document_text
    next_step = (" — son texte se produit par une app (clic droit › « Envoyer vers… » : lecture, "
                 "transcription, description), puis s'ajoute au RAG depuis son résultat")
    if Path(name or str(disk_path)).suffix.lower() not in TEXT_DOCUMENT_EXTS:
        return None, _refusal(f"« {name} » n'est pas un document texte{next_step}")
    try:
        text = read_document_text(Path(disk_path))
    except Exception as e:                   # dépendance manquante, fichier abîmé : on le DIT
        logger.warning('[memory.index] texte illisible : %s (%s)', name, e)
        return None, _refusal(f"« {name} » : texte illisible ({e})")
    if not (text or '').strip():
        return None, _refusal(f"« {name} » ne porte aucun texte lisible "
                              f"(document scanné ?){next_step}")
    return text, None


def add_upload_to_rag(user, received, *, level='', org_unit='', project=''):
    """Ajoute au RAG un fichier TÉLÉVERSÉ depuis la card de « Mon RAG » (2026-12-02) — un
    `media_paths.ReceivedInput`. Son texte entre ; le fichier ne se garde pas (il n'est pas déposé
    dans le gestionnaire : le RAG garde des fragments de texte, `RagChunk`). Les règles sont celles
    d'un fichier du gestionnaire (`_document_text`), le niveau celui du geste ou du profil. Re-téléverser
    le même texte met le document à jour (`adhoc:<uid>:<empreinte>`, `add_text_to_rag`) ; `source_ref`
    = le nom du fichier, ce que « Mon RAG » affiche et que le rappel cite."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return _refusal('utilisateur requis', 403)
    name = os.path.basename(getattr(received, 'name', '') or 'document')
    with received.readable_path() as disk_path:
        return add_document_text_to_rag(user, disk_path, name, level=level, org_unit=org_unit,
                                        project=project, origin={'gesture': 'rag.upload'})


def add_document_text_to_rag(user, disk_path, name, *, level='', org_unit='', project='',
                             origin=None):
    """Le TEXTE d'un document lu sur le disque entre au RAG sous son nom (`name`), par les règles
    d'un document texte (`_document_text`) : le même texte re-ajouté met le document à jour
    (`adhoc:<uid>:<empreinte>`, `add_text_to_rag`) — d'où son usage par le téléversement de « Mon
    RAG » et par « garder aussi dans mon RAG » d'un port de contexte, où N cards portent chacune
    sa copie du même fichier (`port_fields.store_received_ports`) : un seul document au RAG, autant
    d'origines (`origin`, la filiation de chaque card) que de gestes."""
    text, rejection = _document_text(disk_path, name)
    if rejection:
        return rejection
    res = add_text_to_rag(user, text, source_ref=name, level=level, org_unit=org_unit,
                          project=project, origin=origin)
    if not res.get('erreur'):
        res['origine'] = 'fichier'
    return res


def kept_text_origin(element, path) -> dict:
    """L'origine d'un texte gardé au RAG au dépôt d'une card (« Garder aussi dans mon RAG » d'un
    port de contexte, `port_fields.store_received_ports`) : la card et le fichier dont il vient — la
    FILIATION que l'effacement, la confirmation et « source disparue » lisent."""
    from ..models import LineageLink
    return {'relation': LineageLink.RELATION_KEPT_TEXT, 'source': element, 'path': path,
            'gesture': 'card.keep_in_rag'}


def add_file_to_rag(user, path, *, level='', org_unit='', project=''):
    """Ajoute au RAG un FICHIER de l'utilisateur, désigné par son chemin dans le gestionnaire de
    fichiers (relatif à `media/`, ou `mounts/<id>/…` pour un dossier connecté).

    Deux cas, et l'ordre compte :
      ① le fichier est la SORTIE d'un élément de l'utilisateur (`send_to.item_for_output_path`,
        le résolveur du menu de l'arbre) → c'est le geste de l'ÉLÉMENT : son texte tel que l'app
        l'a produit, sous `<app>:<pk>`. Ré-extraire le fichier donnerait un second texte,
        différent de celui que l'utilisateur voit (§7ter) ;
      ② sinon, un document DÉJÀ TEXTUEL (txt, md, csv, pdf à couche texte, docx, html) → son
        texte (`reference_comprehension.read_document_text`). Une image, un son, un PDF scanné sont
        REFUSÉS avec la marche à suivre : leur texte, c'est une app qui le produit.

    La garde de chemin est celle du gestionnaire (`filemanager.services.resoudre_chemin_lisible`,
    `is_path_allowed`), jamais une copie. `source_id` = `file:<uid>:<empreinte du chemin>` (le
    champ tient 64 caractères, un chemin non) : re-ajouter le même fichier le met à jour ;
    `source_ref` = le chemin, ce que « Mon RAG » affiche et que le rappel cite."""
    from wama.common.services.send_to import item_for_output_path
    from wama.common.services.user_files import is_mount_path
    from wama.filemanager.services import resoudre_chemin_lisible

    if user is None or not getattr(user, 'is_authenticated', False):
        return _refusal('utilisateur requis', 403)
    rel = (path or '').replace('\\', '/').lstrip('/')
    disk_path, error = resoudre_chemin_lisible(user, rel)
    if error is not None:
        message, status = error
        return _refusal(message, status)
    if disk_path.is_dir():
        return _refusal("un dossier ne s'ajoute pas au RAG : sélectionner ses fichiers")

    if not is_mount_path(rel):
        surface, element = item_for_output_path(user, rel)
        if element is not None:
            res = add_item_to_rag(user, surface, element.pk, level=level, org_unit=org_unit,
                                  project=project)
            if not res.get('erreur'):
                res['via'] = f'{surface}:{element.pk}'
            return res

    text, rejection = _document_text(disk_path, disk_path.name)
    if rejection:
        return rejection

    chosen = bool((level or '').strip())
    level, unit = gesture_level(user, level, org_unit)
    res = add_to_rag(user, text, source_ref=rel, source_id=_file_source_id(user, rel),
                     source_kind='doc', niveau=level if chosen else None, org_unit=unit,
                     project=project, origin={'path': rel, 'gesture': 'rag.file'})
    if res.get('erreur'):
        return _refusal(res['erreur'])
    res['origine'] = 'fichier'
    return res


def _file_source_id(user, rel) -> str:
    """Le `source_id` d'un fichier qui entre au RAG pour lui-même : l'empreinte de son chemin EXACT
    (pas `content_hash`, qui plie la casse : deux fichiers dont le nom ne diffère que par la casse
    sont deux documents)."""
    return f"file:{user.pk}:{hashlib.sha256(rel.encode('utf-8')).hexdigest()[:16]}"


def path_source_id(user, path) -> str:
    """Le `source_id` sous lequel le fichier `path` entre (ou est entré) au RAG — la règle
    d'`add_file_to_rag` : celui de l'élément dont il est la SORTIE, sinon le sien."""
    from wama.common.services.send_to import item_for_output_path
    from wama.common.services.user_files import is_mount_path

    rel = (path or '').replace('\\', '/').lstrip('/')
    if not rel:
        return ''
    if not is_mount_path(rel):
        surface, element = item_for_output_path(user, rel)
        if element is not None:
            return f'{surface}:{element.pk}'
    return _file_source_id(user, rel)


def rag_levels(user, source_id='') -> dict:
    """Les NIVEAUX qu'un geste du RAG offre à `user` (2026-12-08, Fabien : « On ne peut choisir
    aucune option comme le niveau auquel on veut l'ajouter ») : `{'levels': [{value, label}],
    'current': <niveau du document source_id, '' s'il n'est pas au RAG>}`, dans la forme de la
    portée commune (`private`, `unit:<id>`, `project:<id>`). La liste est celle du partage, bornée
    par le registre du RAG (`sharing.scope_choices(user, RagDocument)` — ses `share_scopes`, l'unité
    principale seule) : le sous-menu du menu « … », de l'arbre et de « Mon RAG » la lit, la modale
    « Partager… » la même. Les PERSONNES restent à la modale."""
    from ..models import RagDocument
    from ..services.sharing import scope_choices, scope_value

    document = (RagDocument.objects.filter(user=user, source_id=source_id).first()
                if source_id else None)
    return {'levels': scope_choices(user, RagDocument),
            'current': scope_value(document) if document is not None else ''}


def add_text_to_rag(user, text, *, source_ref, source_id=None, level='', org_unit='',
                    project='', origin=None):
    """Ajoute au RAG un TEXTE qui n'est ni un élément d'app ni un fichier — le geste, avec le
    niveau du geste ou le défaut du profil, et le refus à la forme des deux autres (`status`).

    Premier appelant (2026-12-01) : le nœud de sortie « Ajouter au RAG » du Studio, quand l'amont
    rend un texte sans élément (le nœud « Texte », une fonction). `source_id` absent : celui
    d'`add_to_rag` (`adhoc:<uid>:<empreinte>`), donc le même texte re-ajouté ne se duplique pas."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return _refusal('utilisateur requis', 403)
    chosen = bool((level or '').strip())
    level, unit = gesture_level(user, level, org_unit)
    res = add_to_rag(user, text, source_ref=source_ref, source_id=source_id, source_kind='doc',
                     niveau=level if chosen else None, org_unit=unit, project=project,
                     origin=origin if origin is not None else {'gesture': 'rag.text'})
    if res.get('erreur'):
        return _refusal(res['erreur'])
    res['origine'] = 'texte'
    return res


#: Le texte d'une PAGE web gardé au plus : une page, pas un site (au-delà, il est tronqué et le
#: résultat le dit).
WEB_PAGE_MAX_CHARS = 200_000


def add_url_to_rag(user, url, *, level='', org_unit='', project=''):
    """Ajoute au RAG le texte d'une PAGE WEB publique, désignée par son adresse (2026-11-26,
    demande de Fabien : « fournir l'url du site du laboratoire pour l'ajouter directement au RAG
    sans devoir passer par une application »). Une page à la fois ; un site entier viendra après.

    La lecture est celle de l'assistant (`web_search.read_web_page`) : garde contre les adresses
    internes à chaque redirection (`url_guard`), proxy sortant commun, taille bornée, HTML rendu en
    texte lisible. Un média ou un document n'est pas une page : il se dépose dans une app, ou dans
    le gestionnaire de fichiers puis « Ajouter au RAG ». `source_id` = `url:<uid>:<empreinte de
    l'adresse>` : re-ajouter la même adresse RELIT la page et met le document à jour ;
    `source_ref` = l'adresse finale, ce que « Mon RAG » affiche et que le rappel cite."""
    from wama.common.utils.source_ingest import is_remote
    from wama.common.utils.url_guard import UrlRefusee
    from wama.common.utils.web_search import read_web_page

    if user is None or not getattr(user, 'is_authenticated', False):
        return _refusal('utilisateur requis', 403)
    url = (url or '').strip()
    if not is_remote(url):
        return _refusal("une adresse web commence par http:// ou https://")
    chosen = bool((level or '').strip())
    level, unit = gesture_level(user, level, org_unit)
    if parse_level(level)[0] not in write_levels():
        return _refusal(f"niveau non ouvert : {level}")
    try:
        page = read_web_page(url, max_chars=WEB_PAGE_MAX_CHARS)
    except UrlRefusee as e:
        return _refusal(f"adresse refusée : {e}", 403)
    except Exception as e:                   # réseau, statut HTTP, encodage : on le DIT
        logger.warning('[memory.index] page illisible : %s (%s)', url, e)
        return _refusal(f"la page n'a pas pu être lue ({type(e).__name__})")
    if page.get('error'):
        return _refusal(page['error'])
    text = (page.get('text') or '').strip()
    if not text:
        return _refusal("la page ne porte aucun texte lisible")
    fingerprint = hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]
    res = add_to_rag(user, text, source_ref=page.get('final_url') or url,
                     source_id=f'url:{user.pk}:{fingerprint}', source_kind='doc',
                     niveau=level if chosen else None, org_unit=unit,
                     project=project, origin={'path': url, 'gesture': 'rag.url'})
    if res.get('erreur'):
        return _refusal(res['erreur'])
    res['origine'] = 'page web'
    res['tronque'] = bool(page.get('truncated'))
    return res


def add_source_to_rag(user, source, **where):
    """UNE source vers le RAG, par le geste de sa nature — l'aiguillage que partagent la route
    d'ajout (`views.rag_ajouter` : le menu « … », l'arbre, la card de « Mon RAG ») et le nœud
    « Ajouter au RAG » du Studio (2026-12-03 : chacun tenait le sien). `source` nomme UNE nature :
    `{'item': (app, pk)}`, `{'url': …}`, `{'upload': ReceivedInput}`, `{'path': …}`, ou
    `{'text': …, 'source_ref': …}` (les premiers mots du texte, sans référence). `where` : le niveau
    du geste (`level`, `org_unit`, `project`) ; absent, celui du profil."""
    if 'item' in source:
        app_name, pk = source['item']
        return add_item_to_rag(user, app_name, pk, **where)
    if 'url' in source:
        return add_url_to_rag(user, source['url'], **where)
    if 'upload' in source:
        return add_upload_to_rag(user, source['upload'], **where)
    if 'path' in source:
        return add_file_to_rag(user, source['path'], **where)
    text = str(source.get('text') or '')
    return add_text_to_rag(user, text, source_ref=source.get('source_ref') or ' '.join(text.split()[:8]),
                           **where)


def _source_label(source) -> str:
    """Le nom sous lequel une source se dit à l'utilisateur."""
    if source.get('item'):
        return ':'.join(str(part) for part in source['item'])
    if source.get('upload'):
        return getattr(source['upload'], 'name', '') or 'document'
    if source.get('path'):
        return os.path.basename(str(source['path']))
    return source.get('url') or str(source.get('text') or '')[:60]


def add_sources_to_rag(user, sources, **where) -> dict:
    """PLUSIEURS sources d'un même geste : chacune entre par `add_source_to_rag`, un refus n'arrête
    pas les autres. Rend `{'added': [résultat + 'source'], 'rejected': ['nom : raison'],
    'status'}` — `status` est celui du dernier refus (le code HTTP à rendre quand rien n'est entré)."""
    added, rejected, status = [], [], 400
    for source in sources:
        label = _source_label(source)
        res = add_source_to_rag(user, source, **where)
        if res.get('erreur'):
            rejected.append(f"{label} : {res['erreur']}")
            status = res.get('status', 400)
        else:
            res.pop('status', None)
            added.append(dict(res, source=label))
    return {'added': added, 'rejected': rejected, 'status': status}


def remove_from_rag(user, source_id):
    """
    Retire un document du RAG — tous ses fragments, son ancre, et les partages EN PERSONNE qui le
    visaient (retirés, la mémoire les garde). Rend le nombre de fragments supprimés.

    Ne touche que ce que POSSÈDE `user` : on ne retire pas le document d'un collègue, même
    partagé dans la même unité. C'est le pendant du geste d'ajout, et la condition posée dès
    l'objection : ce qui entre par un geste doit pouvoir sortir par un geste.
    """
    from ..models import RagChunk, RagDocument
    from ..services.access_requests import close_all

    n, _ = RagChunk.objects.filter(user=user, source_id=source_id).delete()
    for document in RagDocument.objects.filter(user=user, source_id=source_id):
        # Ce qui le visait se clôt comme pour toute ligne retirée, ses personnes prévenues
        # (`access_requests.close_all`, écart 6 de `WAMA_COLLABORATION §4.8`).
        close_all(document, user)
        document.delete()
    if n:
        logger.info('[memory.index] %s retiré du RAG (%s fragments)', source_id, n)
    return n


def _item_sources(instances) -> list:
    """Les `source_id` sous lesquels `instances` sont entrées au RAG : `<clé>:<pk>`, la référence
    que pose `add_item_to_rag`, sous chaque clé qui déclare leur modèle (`DetailRegistry`)."""
    from ..utils.detail_registry import DetailRegistry
    keys = [(name, DetailRegistry.get(name)['model']) for name in DetailRegistry.registered_apps()]
    return [f'{name}:{o.pk}' for o in instances for name, model in keys if model is type(o)]


def _file_sources(paths) -> list:
    """Les `source_id` des fichiers `paths` (relatifs à `MEDIA_ROOT`) versés au RAG POUR EUX-MÊMES
    (`add_file_to_rag`, `file:<uid>:<empreinte>`, leur chemin en `source_ref`) — chez tout compte.
    La référence vit sur l'ancre ET sur les fragments (`add_to_rag`) : un fragment sans ancre
    (document d'avant l'ancre) se retrouve aussi."""
    from ..models import RagChunk, RagDocument
    refs = sorted({str(path) for path in paths if path})
    if not refs:
        return []
    return sorted(set(RagDocument.objects.filter(source_id__startswith='file:', source_ref__in=refs)
                      .values_list('source_id', flat=True))
                  | set(RagChunk.objects.filter(source_id__startswith='file:', source_ref__in=refs)
                        .values_list('source_id', flat=True)))


def source_disk_path(user, rel):
    """Le chemin DISQUE du fichier `rel` de `user` : relatif à `MEDIA_ROOT`, ou l'adresse
    `mounts/<id>/…` d'un dossier connecté — lue par `user_files.live_mount_path` (la règle du
    gestionnaire : le montage doit être le sien, `..` refusé, « vivant » au sens de `mount_alive`),
    sans remonter un distant tombé (une lecture de page ne l'attend pas). `''` quand l'adresse ne
    désigne rien (dossier connecté retiré, `..` qui sort des médias) ; None quand le dossier
    connecté ne répond pas — on ne sait pas."""
    from django.conf import settings

    from ..services.user_files import is_mount_path, live_mount_path
    rel = str(rel or '').replace('\\', '/').lstrip('/')
    if not is_mount_path(rel):
        if '..' in rel.split('/'):
            return ''
        return os.path.join(settings.MEDIA_ROOT, rel)
    target, mount = live_mount_path(rel, user, remount=False)
    if mount is None:
        return ''
    return None if target is None else str(target)


def _kept_text_sources(user, paths) -> list:
    """Les `source_id` du TEXTE de ces fichiers gardé au RAG de `user` par « Garder aussi dans mon
    RAG » d'un port de contexte (`port_fields.store_received_ports` → `add_document_text_to_rag`) :
    un document identifié par son texte (`adhoc:<uid>:<empreinte>`, la règle d'`add_to_rag`), que
    son nom ne relie à aucune card — il se retrouve en relisant le fichier. Seuls les documents
    texte se relisent (`_document_text`) ; un fichier illisible n'en a pas.
    Ne relit RIEN quand le compte n'a aucun texte gardé : l'extraction (PDF, DOCX) coûte, et elle
    précède l'ouverture d'une confirmation ou tourne chaque nuit (préavis de la rétention)."""
    from ..models import RagChunk, RagDocument
    from .store import content_hash
    if user is None or not getattr(user, 'pk', None) or not paths:
        return []
    prefix = f'adhoc:{user.pk}:'
    kept = (set(RagDocument.objects.filter(user=user, source_id__startswith=prefix)
                .values_list('source_id', flat=True))
            | set(RagChunk.objects.filter(user=user, source_id__startswith=prefix)
                  .order_by().values_list('source_id', flat=True).distinct()))
    if not kept:
        return []
    found = []
    for path in paths:
        disk = source_disk_path(user, path)
        if not disk or not os.path.isfile(disk):
            continue
        text, _rejection = _document_text(disk, os.path.basename(str(path)))
        source_id = f'{prefix}{content_hash(text.strip())[:12]}' if (text or '').strip() else ''
        if source_id in kept:
            found.append(source_id)
    return found


def rag_documents_from(user, instances, paths=()) -> list:
    """Les documents du RAG de `user` tirés de ce qu'un retrait ORDINAIRE emporte — `instances` (les
    cards, le lot), et `paths`, les fichiers qu'il libère (`released_files.freed_by`) : l'élément
    versé par « Ajouter au RAG », un fichier versé pour lui-même, le texte gardé par « Garder aussi
    dans mon RAG ». Décision de Fabien du 2026-12-25 : un retrait ne les retire pas du RAG (c'est un
    geste à part, que « Mon RAG » défait) ; il en INFORME l'utilisateur et lui DEMANDE s'il faut les
    retirer aussi — la confirmation de suppression le propose, case décochée.
    Le même geste vaut pour toute suppression qui emporte un fichier : le gestionnaire de fichiers et
    la médiathèque (`instances` vide, `common:api_rag_from_files`), le préavis de la rétention
    (`retention.expiring_rag_documents`) — Q2 de `WAMA_MEMORY §7ter`, décision du 2026-12-25.
    Rend `[{'source_id', 'name', 'shared', 'others'}]`, triés — `shared` : avec qui il est partagé
    (`_sharing_of`, '' s'il est privé) ; `others` : combien d'AUTRES origines vivantes le document garde
    (un autre geste, une autre card — la FILIATION, `services/lineage.py`), ce que la confirmation dit ;
    seuls ceux de `user` (on ne retire pas le document d'un autre, `remove_from_rag`). L'effacement
    RGPD a sa propre lecture (`erase_items_from_rag`).

    Les documents se trouvent par leurs liens de filiation ; ceux d'avant la filiation (aucun lien,
    2026-12-26) par les règles qui les retrouvaient avant (`_legacy_documents`)."""
    from ..models import RagChunk, RagDocument
    if user is None or not getattr(user, 'pk', None):
        return []
    linked, others = _linked_documents(instances, paths, user=user)
    legacy, _sources = _legacy_documents(instances, paths, user)
    sources = set(linked) | {source for owner, source in legacy if owner == user.pk}
    if not sources:
        return []
    anchors = {d.source_id: d for d in RagDocument.objects.filter(user=user, source_id__in=sources)
               .select_related('scope_org_unit', 'scope_project')}
    found = {source_id: d.source_ref for source_id, d in anchors.items()}
    for source_id, source_ref in (RagChunk.objects.filter(user=user, source_id__in=sources)
                                  .exclude(source_id__in=list(found))
                                  .order_by().values_list('source_id', 'source_ref').distinct()):
        found.setdefault(source_id, source_ref)        # un document d'avant l'ancre
    shared = _sharing_of(list(anchors.values()))
    return [{'source_id': source_id, 'name': citable_ref(source_id, source_ref),
             'shared': shared.get(source_id, ''), 'others': others.get(source_id, 0)}
            for source_id, source_ref in sorted(found.items())]


def _linked_documents(instances, paths, user=None):
    """`({source_id: document}, {source_id: autres origines vivantes})` — les documents du RAG
    ISSUS de ces éléments ou de ces fichiers (leurs liens de filiation), de `user` seul s'il est
    donné ; « autres » : les origines qui les portent encore si ceux-là partent."""
    from ..models import RagDocument
    from ..services import lineage
    links = list(lineage.issued_from(instances, paths, model=RagDocument))
    ids = sorted({int(link.derived_object_id) for link in links if link.derived_object_id.isdigit()})
    if not ids:
        return {}, {}
    documents = RagDocument.objects.filter(pk__in=ids)
    if user is not None:
        documents = documents.filter(user=user)
    by_id = lineage.origins(RagDocument, ids)
    found, others = {}, {}
    for document in documents:
        found[document.source_id] = document
        others[document.source_id] = len(lineage.still_issued(by_id.get(str(document.pk), []),
                                                               leaving=links))
    return found, others


def _legacy_documents(instances, paths, user):
    """`({(compte, source_id)}, [source_id])` — les documents que les règles d'AVANT la filiation
    retrouvent (la clé de l'élément, le chemin du fichier, le texte gardé relu dans le fichier) et
    qui n'ont AUCUN lien : un document qui en a un, la filiation seule en décide. Par document, pas
    par `source_id` : le même `<app>:<pk>` vit au RAG de plusieurs comptes. `user` : le RAG où
    chercher le texte gardé (None : nulle part). Disparaît quand plus aucun document d'avant le
    2026-12-26 ne vit."""
    from ..models import RagChunk, RagDocument
    from ..services import lineage
    sources = sorted(set(_item_sources(instances)) | set(_file_sources(paths))
                     | (set(_kept_text_sources(user, paths)) if user is not None else set()))
    if not sources:
        return set(), []
    rows = list(RagDocument.objects.filter(source_id__in=sources)
                .values_list('pk', 'user_id', 'source_id'))
    with_links = lineage.origins(RagDocument, [pk for pk, _owner, _source in rows])
    pairs = {(owner, source) for pk, owner, source in rows if str(pk) not in with_links}
    anchored = {(owner, source) for _pk, owner, source in rows}
    pairs |= {pair for pair in RagChunk.objects.filter(source_id__in=sources, user__isnull=False)
              .order_by().values_list('user_id', 'source_id').distinct()
              if pair not in anchored}             # des fragments d'avant l'ancre
    return pairs, sources


def _persons_by_document(pks) -> dict:
    """`{pk de l'ancre: n}` — à combien de personnes chaque document est partagé EN PERSONNE : les
    accords en vigueur et les propositions qui attendent leur réponse, la lecture de
    `sharing.persons_of` (ce que montrent la modale et « Mes partages ») — un retrait les clôt
    toutes deux (`remove_from_rag` → `close_all`). La lecture de « Mon RAG » (`list_rag`) et de la
    confirmation d'une suppression (`rag_documents_from`), en une requête pour toute la liste."""
    from django.db.models import Count, Q

    from ..models import ObjectGrant, RagDocument
    pks = [pk for pk in pks if pk]
    if not pks:
        return {}
    offered = getattr(ObjectGrant, 'STATE_OFFERED', 'offered')
    return dict(ObjectGrant.objects
                .filter(Q(pk__in=ObjectGrant.in_force().values('pk')) | Q(state=offered))
                .filter(object_type=RagDocument._meta.label, beneficiary__isnull=False,
                        level__in=ObjectGrant.VISIBLE_LEVELS, object_id__in=pks)
                .values('object_id').annotate(n=Count('beneficiary', distinct=True))
                .values_list('object_id', 'n'))


def _sharing_of(anchors) -> dict:
    """`{source_id: 'LESCOT, 2 personnes'}` — avec qui chaque document est PARTAGÉ, '' s'il est
    privé. Ce qu'une confirmation de suppression dit à côté de la case « retirer aussi du RAG » :
    la cocher retire aussi le document à ceux qui le reçoivent (`remove_from_rag` → `close_all`,
    ils en sont prévenus) — remarque du concile du 2026-12-25, retenue par Fabien."""
    from ..services.sharing import scope_label
    persons = _persons_by_document([d.pk for d in anchors])
    return {document.source_id: _shared_text(scope_label(document), persons.get(document.pk, 0))
            for document in anchors}


def _shared_text(scope, persons) -> str:
    """« LESCOT, 2 personnes » — la portée d'un document et à combien de personnes il est partagé
    en personne, '' s'il est privé."""
    parts = [scope] + ([f"{persons} personne{'s' if persons > 1 else ''}"] if persons else [])
    return ', '.join(p for p in parts if p)


def sources_gone(user, documents) -> set:
    """Les `source_id` des documents de `user` dont la SOURCE a disparu (Q3 de `WAMA_MEMORY §7ter`,
    décision de Fabien du 2026-12-25) : l'élément d'un `<app>:<pk>` n'existe plus, le fichier d'un
    `file:…` (son chemin en `source_ref`) n'est plus sur le disque. « Mon RAG » le MARQUE, avec
    « Retirer » à côté — rien ne sort du RAG sans geste. Un texte gardé, saisi ou téléversé
    (`adhoc:`) et une page web (`url:`) n'ont pas de source à vérifier : jamais marqués.
    `documents` : `[{'source_id', 'source_ref'}]` (les lignes de `list_rag`). Une requête par app,
    et une par fichier d'un dossier connecté. Un fichier d'un dossier connecté (`mounts/<id>/…`) se lit là où il est (`source_disk_path`) :
    disparu si le fichier n'y est plus ou si le dossier connecté a été retiré ; jamais marqué quand
    le dossier ne répond pas (un distant tombé, même si son point de montage vide reste, n'a rien
    perdu)."""
    from ..utils.detail_registry import DetailRegistry
    gone, by_app = set(), {}
    registered = set(DetailRegistry.registered_apps())
    followed = _file_paths_by_lineage(user, documents)
    for d in documents:
        source_id = d.get('source_id') or ''
        head, _, rest = source_id.partition(':')
        if head == 'file':
            ref = followed.get(source_id) or str(d.get('source_ref') or '')
            disk = source_disk_path(user, ref) if ref else None
            # `exists` suit un lien : l'entrée POINTÉE d'une card dont la cible ne mène plus à rien
            # compte aussi comme disparue.
            if disk == '' or (disk and not os.path.exists(disk)):
                gone.add(source_id)
        elif head in registered and rest.isdigit():
            by_app.setdefault(head, {})[int(rest)] = source_id
    for app, wanted in by_app.items():
        model = DetailRegistry.get(app)['model']
        alive = set(model.objects.filter(pk__in=list(wanted)).values_list('pk', flat=True))
        gone.update(source_id for pk, source_id in wanted.items() if pk not in alive)
    gone.update(_gone_by_lineage(user, documents))
    return gone


def _file_paths_by_lineage(user, documents) -> dict:
    """`{source_id: chemin}` des documents `file:` de `user` qui ont un lien de filiation : le chemin
    que le lien SUIT (`file_references.repoint` le déplace avec le fichier, marche ② du 2026-12-26) —
    la `source_ref` garde celui du dépôt. Sans lui, un fichier renommé était dit « source disparue »."""
    from ..models import RagDocument
    from ..services import lineage
    wanted = [d.get('source_id') for d in documents
              if str(d.get('source_id') or '').startswith('file:')]
    if user is None or not wanted:
        return {}
    by_pk = dict(RagDocument.objects.filter(user=user, source_id__in=wanted)
                 .values_list('pk', 'source_id'))
    found = {}
    for pk, links in lineage.origins(RagDocument, list(by_pk)).items():
        paths = sorted(link.source_path for link in links
                       if link.source_path and not link.source_object_id)
        if paths:
            found[by_pk[int(pk)]] = paths[0]
    return found


def _gone_by_lineage(user, documents) -> set:
    """Les documents de `user` (hors fichiers, que leur chemin dit) dont AUCUNE origine ne vit plus
    (`lineage.still_issued`) — le texte gardé au dépôt de cards toutes retirées. Un document versé par
    un geste sans élément (un texte, un téléversement, une page) garde toujours une origine."""
    from ..models import RagDocument
    from ..services import lineage
    wanted = [d.get('source_id') for d in documents
              if d.get('source_id') and not str(d.get('source_id')).startswith('file:')]
    if user is None or not wanted:
        return set()
    by_pk = dict(RagDocument.objects.filter(user=user, source_id__in=wanted)
                 .values_list('pk', 'source_id'))
    return {by_pk[int(pk)] for pk, links in lineage.origins(RagDocument, list(by_pk)).items()
            if not lineage.still_issued(links)}


def erase_items_from_rag(instances, paths=(), owner=None) -> int:
    """L'EFFACEMENT RGPD d'un élément (2026-12-24, décision de Fabien : « le propriétaire efface
    partout ») : les documents du RAG tirés de `instances` — leur référence `<clé>:<pk>`, celle que
    pose `add_item_to_rag`, sous chaque clé qui déclare leur modèle (`DetailRegistry`) —, CHEZ TOUT
    LE MONDE, pas seulement chez le propriétaire (un administrateur indexe aussi l'élément d'un
    autre). Chacun se retire par le geste de son auteur (`remove_from_rag` : fragments, ancre, et
    les partages qui le visaient). Rend le nombre de documents.

    `paths` : les fichiers que l'effacement supprime (relatifs à `MEDIA_ROOT`) — un fichier versé au
    RAG POUR LUI-MÊME (`add_file_to_rag`, `file:<uid>:<empreinte>`, son chemin en `source_ref`) part
    aussi : un fragment garde le texte mot pour mot (`Embedded.content`), le rappel le rendrait
    encore, citant un fichier effacé (décision de Fabien du 2026-12-24 : « effacer aussi »).

    `owner` : le propriétaire de l'élément — le TEXTE de ses fichiers qu'il a gardé par « Garder aussi
    dans mon RAG » (`_kept_text_sources`, lu AVANT que les fichiers partent) sort aussi (Q1 de
    `WAMA_MEMORY §7ter`, décision de Fabien du 2026-12-25 : une copie mot pour mot de la donnée
    effacée serait une faille ; le RGPD ne demande pas si l'on a voulu la garder).

    Depuis le 2026-12-26 (décision de Fabien, `ROUTE §10.7.17`), la FILIATION en décide
    (`services/lineage.py`) : le lien d'un document à la card qui l'a produit ou gardé ne dépend pas du
    propriétaire courant — le texte gardé par le DÉPOSANT part aussi après une CESSION (a) — et un
    document tiré de plusieurs origines (le même texte téléversé à part sur « Mon RAG », la même card
    en deux exemplaires d'un lot) ne part qu'avec la DERNIÈRE qui vit (b) : les liens des éléments
    effacés partent, le document reste s'il en garde un. Les documents d'avant la filiation suivent
    les règles d'avant (`_legacy_documents`, le RAG de `owner` seul pour le texte gardé)."""
    from django.contrib.auth import get_user_model

    from ..models import LineageLink, RagChunk, RagDocument
    from ..services import lineage

    links = list(lineage.issued_from(instances, paths, model=RagDocument))
    linked, others = _linked_documents(instances, paths)
    leaving = [d for source_id, d in linked.items() if not others.get(source_id)]
    # Lu AVANT que les liens partent : un document qui en avait relève de la filiation seule.
    legacy, sources = _legacy_documents(instances, paths, owner)
    LineageLink.objects.filter(pk__in=[link.pk for link in links]).delete()
    pairs = {(d.user_id, d.source_id) for d in leaving} | legacy
    people = get_user_model().objects.in_bulk({user_id for user_id, _source in pairs})
    documents = 0
    for user_id, source in sorted(pairs):
        documents += RagDocument.objects.filter(user_id=user_id, source_id=source).count()
        remove_from_rag(people[user_id], source)
    if sources:
        RagChunk.objects.filter(source_id__in=sources, user__isnull=True).delete()   # sans auteur
    if pairs:
        logger.info('[memory.index] effacement : %s retiré(s) du RAG (%d documents)',
                    ', '.join(source for _user, source in sorted(pairs)), documents)
    return documents


def set_rag_level(user, source_id, *, level, org_unit='', project=''):
    """Change le NIVEAU d'un document déjà au RAG (2026-11-26, demande de Fabien : « je ne peux
    pas le remonter au niveau du labo » ; projet et public depuis le 2026-12-01). Les mêmes règles
    qu'un ajout (`_scope_of`) et le même geste que la modale « Partager… » (`_share`) : les
    vecteurs restent, rien n'est relu. Seuls les documents que `user` POSSÈDE changent, comme pour
    le retrait. `level` s'écrit comme le RAG (`unit`) ou comme la portée commune (`unit:<id>`).
    Rend `{'source_id', 'fragments', 'niveau'}` ou un refus (`erreur`, `status`)."""
    from ..models import RagDocument

    if user is None or not getattr(user, 'is_authenticated', False):
        return _refusal('utilisateur requis', 403)
    document = anchor_of(user, (source_id or '').strip())
    if document is None:
        return _refusal("document introuvable dans votre RAG", 404)
    visibility, unit_id, project_id, reason = _scope_of(user, level, org_unit or None, project)
    if visibility is None:
        return _refusal(reason)
    denial = _share(user, document, visibility, unit_id, project_id)
    if denial:
        return _refusal(denial)
    n = document.chunks().count()
    logger.info('[memory.index] %s passé au niveau %s (%s fragments)', source_id, level, n)
    return {'source_id': document.source_id, 'fragments': n, 'niveau': parse_level(level)[0]}


def anchor_of(user, source_id):
    """L'ancre (`RagDocument`) d'un document de `user`, ou None s'il n'a aucun fragment. Un document
    dont les fragments n'ont pas d'ancre — écrits par le code d'avant la migration `common/0045`,
    entre le dépôt et la relance — la reçoit ici, à la portée de ses fragments."""
    from ..models import RagChunk, RagDocument

    document = RagDocument.objects.filter(user=user, source_id=source_id).first()
    if document is not None:
        return document
    first = RagChunk.objects.filter(user=user, source_id=source_id).order_by('ordinal').first()
    if first is None:
        return None
    return RagDocument.objects.create(
        user=user, source_id=source_id, source_ref=first.source_ref, visibility=first.visibility,
        scope_org_unit_id=first.scope_org_unit_id, scope_project_id=first.scope_project_id)


def _join_chunks(contents) -> str:
    """Le texte d'un document recomposé de ses fragments, dans l'ordre (`ordinal`) : le
    recouvrement que le découpage laisse entre deux fragments voisins (`split_text`,
    `CHUNK_OVERLAP`) ne se répète pas. Un recouvrement se reconnaît sur au moins `CHUNK_OVERLAP //
    4` caractères (quelques lettres communes sont une coïncidence) ; sans lui, les deux fragments
    sont séparés par un saut de ligne."""
    text = ''
    least = max(1, CHUNK_OVERLAP // 4)
    for part in contents:
        part = (part or '').strip()
        if not text:
            text = part
            continue
        overlap = next((k for k in range(min(len(text), len(part), CHUNK_OVERLAP), least - 1, -1)
                        if text.endswith(part[:k])), 0)
        text += part[overlap:] if overlap else '\n' + part
    return text


#: Les documents proposés au choix « Depuis mon RAG », au plus — les plus récents.
PICKABLE_MAX = 200


def pickable_rag(user) -> list:
    """Les documents que `user` peut choisir comme CONTEXTE d'une card (« Depuis mon RAG »,
    2026-12-02) : les siens et ceux qu'on lui a partagés — la lecture de toute liste
    (`scoping.listable_by`), celle de « Partagés avec moi ». `[{'pk', 'name', 'owner', 'mine'}]`,
    les siens d'abord, `PICKABLE_MAX` au plus ; `pk` est l'ancre (`RagDocument`). Une lecture,
    sans écriture : un document d'avant l'ancre (migration `common/0045`) n'y figure pas."""
    from ..models import RagDocument
    from ..utils.scoping import listable_by

    documents = (listable_by(RagDocument.objects.all(), user).select_related('user')
                 .order_by('-created_at')[:PICKABLE_MAX])
    return sorted(({'pk': d.pk, 'name': d.name, 'owner': d.user.get_username(),
                    'mine': d.user_id == user.pk} for d in documents),
                  key=lambda d: not d['mine'])


def rag_document_text(user, pk):
    """Le TEXTE d'un document du RAG que `user` peut lire (le sien, ou partagé avec lui — la règle
    de `pickable_rag`), recomposé de ses fragments : `{'name', 'text'}`, ou None quand il ne le
    voit pas (un document d'autrui non partagé se tait comme un absent)."""
    from ..models import RagChunk, RagDocument
    from ..utils.scoping import listable_by

    try:
        pk = int(pk)
    except (TypeError, ValueError):
        return None
    document = listable_by(RagDocument.objects.all(), user).filter(pk=pk).first()
    if document is None:
        return None
    contents = (RagChunk.objects.filter(user_id=document.user_id, source_id=document.source_id)
                .order_by('ordinal').values_list('content', flat=True))
    return {'name': document.name, 'text': _join_chunks(contents)}


def list_received_rag(user):
    """Les documents d'AUTRES comptes que le rappel de `user` peut retrouver : partagés à une unité
    qui le couvre, à un projet dont il est membre, ou à lui en personne (2026-12-01). Ce que « Mon
    RAG » montre sous « Partagés avec moi » : un partage doit pouvoir être CONSTATÉ, chez celui qui
    le reçoit comme chez celui qui le fait (`WAMA_COLLABORATION §5.3`).

    Rend [{'pk', 'source_ref', 'owner', 'scope', 'to_me', 'set_aside', 'fragments'}] — `to_me` :
    partagé à `user` nommément ; `set_aside` : retiré de son rappel (`reception.hide`, que le
    rappel lit, `store._q_set_aside_by`). La lecture est celle de toute liste
    (`scoping.listable_by`)."""
    from django.db.models import Count

    from ..models import ObjectGrant, RagChunk, RagDocument, ReceivedEntry
    from ..services.sharing import scope_label
    from ..utils.scoping import listable_by

    documents = list(listable_by(RagDocument.objects.all(), user).exclude(user=user)
                     .select_related('user', 'scope_org_unit', 'scope_project')
                     .order_by('-created_at'))
    named = set(ObjectGrant.visible_ids_for(user, RagDocument).values_list('object_id', flat=True))
    aside = set(ReceivedEntry.objects.filter(recipient=user, object_type=RagDocument._meta.label,
                                             hidden_at__isnull=False)
                .values_list('object_id', flat=True))
    counts = {(row['user_id'], row['source_id']): row['n'] for row in
              RagChunk.objects.filter(user_id__in={d.user_id for d in documents},
                                      source_id__in={d.source_id for d in documents})
              .values('user_id', 'source_id').annotate(n=Count('id'))}
    return [{'pk': d.pk, 'source_ref': d.name, 'owner': d.user.get_username(),
             'scope': scope_label(d), 'to_me': d.pk in named, 'set_aside': d.pk in aside,
             'fragments': counts.get((d.user_id, d.source_id), 0)} for d in documents]


def list_rag(user, level: str = '', query: str = '', also=()):
    """
    Les documents de `user` au RAG — ce que montre la page « Mon RAG », et ce que lit
    l'assistant (`tool_api.list_my_rag`, 2026-10-14).

    Rend [{'source_id', 'source_ref', 'fragments', 'vectorises', 'niveau', 'unite', 'scope',
    'pk', 'persons', 'ajoute_le'}] — `unite` : le nom de l'unité d'un document partagé à une
    unité, sinon '' ; `scope` : sa cible telle que la dit le partage commun (« LESCOT »,
    « Projet X », « Public », '' s'il est privé) ; `pk` : son ancre, la cible de la modale
    « Partager… » ; `persons` : à combien de personnes il est partagé en personne ;
    `source_gone` : sa source a disparu (`sources_gone`, 2026-12-25), la page le marque ; `shared` :
    avec qui il est partagé (« LESCOT, 2 personnes », '' s'il est privé), ce que dit son retrait.
    `vectorises < fragments` signale qu'un `reindex` est à faire — la page l'affiche.
    `level` (`user`, `unit`, `project`, `public` ; vide ou `all` = tous) et `query` (dans la
    référence de la source, règle `search_terms.matches` ; `also` : ses traductions) sont les deux filtres de la page.
    """
    from django.db.models import Count, Min

    from ..models import RagChunk, RagDocument
    from ..services.sharing import scope_label
    from .embed import vectorized_q

    niveau_de = {v: k for k, v in LEVEL_VISIBILITY.items()}
    documents = {d.source_id: d for d in RagDocument.objects.filter(user=user)
                 .select_related('scope_org_unit', 'scope_project')}
    persons = _persons_by_document([d.pk for d in documents.values()])
    lignes = (RagChunk.objects.filter(user=user)
              .values('source_id', 'source_ref', 'visibility', 'scope_org_unit__name')
              .annotate(fragments=Count('id'),
                        vectorises=Count('id', filter=vectorized_q()),
                        ajoute_le=Min('created_at'))
              .order_by('-ajoute_le'))
    docs = []
    for l in lignes:
        document = documents.get(l['source_id'])
        docs.append({'source_id': l['source_id'], 'source_ref': l['source_ref'],
                     'fragments': l['fragments'], 'vectorises': l['vectorises'],
                     'niveau': niveau_de.get(l['visibility'], '?'),
                     'unite': l['scope_org_unit__name'] or '',
                     'scope': scope_label(document) if document is not None else '',
                     'pk': document.pk if document is not None else None,
                     'persons': persons.get(document.pk, 0) if document is not None else 0,
                     'ajoute_le': l['ajoute_le']})
    if level and level != 'all':
        docs = [d for d in docs if d['niveau'] == level]
    if query:
        from ..utils.search_terms import matches
        docs = [d for d in docs if matches(d['source_ref'], query, also)]
    gone = sources_gone(user, docs)
    for d in docs:
        d['source_gone'] = d['source_id'] in gone
        d['shared'] = _shared_text(d['scope'], d['persons'])
    return docs


def lab_share_target(user):
    """`(unité, raison)` — ce qu'un partage « labo » ferait SANS unité nommée.

    Porte d'entrée PUBLIQUE de la règle que `_resolve_unit` applique déjà : une seule
    affiliation → c'est elle ; plusieurs → WAMA ne choisit pas, l'utilisateur désigne ;
    aucune → rien à partager. Ajoutée le 2026-09-26 pour que la page de profil DISE ce que
    le mécanisme fait, au lieu de l'affirmer de son côté : elle annonçait « ces
    rattachements vous ouvrent le partage au niveau labo » dès qu'UN seul était reconnu,
    alors que le compte de Fabien en porte trois et que le partage refusait de trancher.
    *Une page qui promet ce que le code refuse est un bug d'interface, pas de présentation.*
    """
    return _resolve_unit(user)


def _unit_by_code(code):
    """`(OrgUnit, '')` d'un code, ou `(None, raison)` — l'unité LOCALE (`OrgUnit.local()`) : un code
    porté aussi par un autre établissement ne désigne jamais la sienne. Une `OrgUnit` passe telle
    quelle. LA lecture d'une unité nommée, pour une unité désignée et pour l'unité principale."""
    from ..models import OrgUnit
    if isinstance(code, OrgUnit):
        return code, ''
    unit = OrgUnit.local().filter(code=code).first()
    return (unit, '') if unit is not None else (None, f"unité inconnue : {code!r}")


def _resolve_unit(user):
    """
    L'unité PRINCIPALE du compte : `(OrgUnit, '')` ou `(None, raison)` — le niveau « unité » sans
    cible. Une unité désignée (la modale « Partager… », un code) suit la règle du partage commun
    depuis le 2026-12-01 (`_scope_of`) : toute unité qui couvre le compte. Avec plusieurs
    affiliations, rien n'est deviné : publier dans la mauvaise entité ne se voit pas.
    """
    from ..models import profile_org_codes

    # L'unité d'une personne : la règle commune (`profile_org_codes`, son unité PRINCIPALE seule
    # depuis le 2026-11-25) — cette fonction en écrivait une copie, à plusieurs affiliations.
    codes = profile_org_codes(getattr(user, 'profile', None))

    if len(codes) == 1:
        unit, _ = _unit_by_code(codes[0])
        if unit is None:
            return None, f"l'affiliation « {codes[0]} » n'a pas d'OrgUnit correspondante"
        return unit, ''
    if not codes:
        return None, ("aucune unité principale sur le profil — elle vient de l'annuaire, et "
                      "se garde depuis « Mes données d'annuaire »")
    return None, (f"plusieurs affiliations ({', '.join(codes)}) : nommer l'unité cible "
                  "via org_unit")
