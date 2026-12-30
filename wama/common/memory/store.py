"""
Les cinq opérations de la mémoire. Doc : `WAMA_MEMORY.md §5-6`.

    remember(...)  écrire un souvenir          (par défaut : NON approuvé, donc invisible)
    recall(...)    retrouver                   (hybride vecteur + lexical, fusionné par RRF)
    forget(...)    invalider                   (par défaut : `valid_to`, JAMAIS un DELETE)
    merge(...)     PROPOSER une fusion         (n'écrit rien)
    expire()       appliquer les TTL           (n'atteint jamais un souvenir approuvé)
    approve(...)   VALIDER humainement         (approuve ET repositionne — 2026-09-09)
    review_queue(user)  ce qu'un compte peut valider (le propriétaire : son souvenir privé —
                        2026-11-28 ; un administrateur, en plus : ce qui est partagé ou porté
                        au commun, jamais le souvenir privé d'autrui — 2026-12-01)

⚠ `approve()` est la SIXIÈME, et son absence était un trou béant : `§6` exigeait une validation
humaine depuis le premier jour, et aucun chemin ne permettait de la faire (vérifié le
2026-09-09 : rien ici, rien en admin, rien en vue). La file de revue se remplissait sans que
personne puisse la vider autrement qu'au `shell`.

Vocabulaire emprunté à memorywire (arXiv 2606.01138) — la FORME du contrat, pas la dépendance
(v0.4, format qui se réserve de casser jusqu'en v0.5). L'emprunter rend un adaptateur externe
possible plus tard sans réécrire les appelants.
"""
from __future__ import annotations

import hashlib
import logging
import re

logger = logging.getLogger(__name__)

#: Constante de la Reciprocal Rank Fusion. 60 est la valeur de la littérature ; elle amortit
#: l'écart entre les premiers rangs, ce qui est exactement le but — un document premier chez un
#: seul ranker ne doit pas écraser un document deuxième chez les deux.
RRF_K = 60

#: Nombre de candidats demandés à CHAQUE ranker avant fusion. Plus large que le `k` final :
#: la fusion n'a d'intérêt que si les listes se recouvrent partiellement.
CANDIDATS_PAR_RANKER = 50

#: Rang minimal pour qu'un appariement lexical COMPTE. Voir `_by_lexical` : Postgres rend
#: 1e-20 sur toutes les lignes quand la requête ne contient aucun terme connu, et `> 0` laissait
#: donc tout passer. Sur ce corpus un vrai appariement note ≥ 0.06 : le seuil est six ordres de
#: grandeur au-dessus du plancher et six en dessous du plus faible vrai positif.
SEUIL_LEXICAL = 1e-6

#: Distance cosinus MAXIMALE pour qu'un voisin vectoriel compte. Sans elle, la recherche
#: vectorielle rend TOUJOURS `k` résultats, si loin soient-ils — le mode d'échec classique du RAG :
#: répondre du plausible plutôt que rien.
#: ⚠ Valeur liée au COUPLE (modèle, corpus) : à re-mesurer si l'on change d'embedder.
#: RE-MESURÉE le 2026-10-19 à la bascule vers qwen3-embedding:4b (requête avec son instruction),
#: sur six requêtes, dix voisins chacune (corpus réel : 8 354 fragments, 2 425 souvenirs) : les
#: voisins PERTINENTS vont de 0,24 à 0,46, le premier sans rapport apparaît à 0,495, et une
#: requête HORS SUJET (« recette de la tarte aux pommes ») a son plus proche voisin à 0,653.
#: 0,48 coupe dans l'écart, à 0,17 du hors sujet. Avec bge-m3, l'ancienne valeur (0,60, mesurée
#: le 2026-08-21) laissait passer ce même hors sujet : son premier voisin était à 0,526.
SEUIL_VECTORIEL = 0.48

#: Poids de la saillance dans le score final. Une saillance de 1.0 majore le score de 25 % —
#: assez pour départager deux résultats proches, trop peu pour faire remonter un hors-sujet.
#: Voir `WAMA_MEMORY.md §8` : la saillance est DÉRIVÉE de gestes réels, jamais d'une inférence.
POIDS_SAILLANCE = 0.25

_ESPACES = re.compile(r'\s+')


class Hit:
    """Un résultat de rappel. `obj` est un `MemoryItem` ou un `RagChunk`."""

    __slots__ = ('obj', 'source', 'score', 'rangs')

    def __init__(self, obj, source, score, rangs):
        self.obj = obj
        self.source = source        # 'memory' | 'rag' | 'docs'
        self.score = score
        self.rangs = rangs          # {'vecteur': 3, 'lexical': 11} — traçabilité du classement

    def __repr__(self):
        return f"<Hit {self.source} #{self.obj.pk} score={self.score:.4f} {self.rangs}>"


def content_hash(text: str) -> str:
    """
    SHA-256 du contenu NORMALISÉ (espaces repliés, casse pliée).

    La normalisation ne touche QUE le hachage — `content` reste verbatim. Elle existe pour que
    deux projections du même fait, écrites à une espace près, ne fassent pas deux souvenirs.
    """
    norme = _ESPACES.sub(' ', (text or '').strip()).casefold()
    return hashlib.sha256(norme.encode('utf-8')).hexdigest()


# ─────────────────────────────────────────────────────────── remember ────────

def remember(content, *, kind, provenance, user=None, subject='', source_app='',
             source_object_type='', source_object_id=None, confidence=None,
             visibility=None, scope_org_unit=None, scope_project=None,
             approved=False, approved_by=None, salience=0.0, valid_from=None,
             embed=True):
    """
    Écrit un souvenir. Rend le `MemoryItem` (créé ou déjà existant), ou `None` en cas d'échec.

    ⚠ `embed=False` écrit SANS TOUCHER AU GPU (`embedding=NULL`), à rattraper par `reindex()`.
    À utiliser dans les trois cas où embarquer à l'écriture est une faute :
      - **projection en masse** (jalon 4 : des milliers de `RunOutcome`) — un appel Ollama par
        ligne serait absurde là où un lot en fait un seul ;
      - **tests** — un smoke ne doit jamais charger un modèle sur la machine de quelqu'un ;
      - **GPU occupé** — une écriture n'a pas à attendre, ni à concurrencer un traitement.
    L'écriture et le calcul du vecteur sont deux choses : la première ne doit jamais échouer ni
    attendre, la seconde peut se faire plus tard et par lot.

    ⚠ `approved=False` PAR DÉFAUT, et un souvenir non approuvé est INVISIBLE au rappel. Seules
    les projections mécaniques (`provenance='projection'`) ont le droit de s'auto-approuver :
    elles ne font que pointer un fait déjà en base, sans inférence. Tout ce qui sort d'un LLM
    passe par une validation humaine — mesure du 2026-07-17 : sur 6 audits wama-dev-ai, les
    affirmations d'absence étaient fausses 4 fois sur 6.

    Dédup : un contenu identique, même propriétaire et même sujet ⇒ on rend l'existant sans
    réécrire ni recalculer d'embedding.
    """
    from django.utils import timezone

    from ..models import MemoryItem, ScopedVisibility
    from .embed import EMBEDDING_MODEL, embed_text

    if not (content or '').strip():
        logger.warning('[memory] remember() sur un contenu vide — ignoré')
        return None

    if provenance != MemoryItem.PROV_PROJECTION and approved and approved_by is None:
        # Garde-fou : « approuvé par personne » est le trou par lequel une sortie LLM entrerait
        # comme un fait. Une projection, elle, n'a pas d'approbateur humain PAR CONSTRUCTION.
        logger.warning("[memory] approbation sans approbateur (provenance=%s) — souvenir écrit "
                       "NON approuvé", provenance)
        approved = False

    h = content_hash(content)
    existant = MemoryItem.objects.filter(content_hash=h, user=user, subject=subject,
                                         valid_to__isnull=True).first()
    if existant is not None:
        _tie_to_what_was_read(existant)
        return existant

    # None si `embed=False` (aucun appel GPU) OU si l'embedder est indisponible : les deux sont
    # des cas NORMAUX, rattrapés par `reindex()`. La ligne s'écrit dans tous les cas.
    vecteur = embed_text(content) if embed else None

    try:
        item = MemoryItem.objects.create(
            content=content,
            content_hash=h,
            embedding=vecteur,
            embedding_model=EMBEDDING_MODEL if vecteur is not None else '',
            kind=kind,
            provenance=provenance,
            user=user,
            subject=subject,
            source_app=source_app,
            source_object_type=source_object_type,
            source_object_id=source_object_id,
            confidence=confidence,
            visibility=visibility or ScopedVisibility.VIS_PRIVATE,
            scope_org_unit=scope_org_unit,
            scope_project=scope_project,
            approved_at=timezone.now() if approved else None,
            approved_by=approved_by if approved else None,
            salience=salience,
            valid_from=valid_from or timezone.now(),
        )
    except Exception:
        logger.exception('[memory] écriture impossible')
        return None
    _tie_to_what_was_read(item)
    if item.approved_at is None:
        announce_review(item)
    return item


#: Le type de la notification d'une file de revue qui attend — déclaré au panneau de la cloche
#: (`notification_panel.STYLE_BY_KIND`).
REVIEW_NOTIFICATION = 'memory_review'


def announce_review(item, *, born: bool = True) -> int:
    """Prévient ceux qui peuvent VALIDER ce souvenir qu'il attend (décision de Fabien, 2026-12-02 :
    la file ne prévenait personne) : son propriétaire pour un souvenir privé, les administrateurs
    pour ce qui est partagé ou porté au commun — la règle de `review_queue`, lue pour chacun. UNE
    notification par compte, qui dit le compte de SA file et se met à jour tant qu'elle n'est pas
    lue (`notify_in_app_grouped`) : les propositions d'un échange arrivent par plusieurs.
    `born` faux : le souvenir vient de QUITTER la file (validé, rejeté) — la notification qui
    attend suit le compte à la baisse, et passe lue quand la file est vide ; rien n'est créé.
    Jamais bloquant ; rend le nombre de notifications créées."""
    try:
        from django.urls import reverse

        from wama.accounts.permissions import administrators
        from wama.common.utils.notifications import notify_in_app_grouped

        from ..models import ScopedVisibility
        private = item.user_id is not None and item.visibility == ScopedVisibility.VIS_PRIVATE
        created = 0
        for account in ([item.user] if private else administrators()):
            waiting = review_queue(account).count()
            if not waiting and born:
                continue
            title = ('' if not waiting else "1 souvenir à valider" if waiting == 1
                     else f"{waiting} souvenirs à valider")
            created += notify_in_app_grouped(
                [account], REVIEW_NOTIFICATION, title,
                body="WAMA ne s'en sert pas tant qu'ils ne sont pas validés. Validez-les ou "
                     "rejetez-les dans « Mes souvenirs ».",
                url=reverse('common:memories'), create=born)
        return created
    except Exception:
        logger.debug('[memory] file de revue non annoncée', exc_info=True)
        return 0


# ───────────────────────────────────────────────────────────── recall ────────

#: Niveaux de RAG sélectionnables AU RAPPEL — c'est le sélecteur voulu par Fabien (2026-08-21) :
#: l'utilisateur choisit son RAG, celui du labo, les deux, ou RIEN. `rag_niveaux=None` = tout ce
#: qui lui est visible (comportement d'avant) ; ensemble VIDE = aucun fragment — « ne rien
#: sélectionner » est un choix légitime, pas un cas d'erreur.
#:   'user'    = mes documents (quel que soit leur niveau de partage) ;
#:   'unit'    = partagés à mes unités — labo/équipe, sous-unités comprises via l'héritage ;
#:   'project' = partagés à mes projets (ouvert à l'écriture depuis le 2026-12-01, `index.write_levels`) ;
#:   'public'  = publics.
NIVEAUX_RAG = ('user', 'unit', 'project', 'public')


def recall(query, *, user, kinds=None, subject=None, k=8, include_rag=True,
           include_memory=True, semantic=True, resident=True, rag_niveaux=None,
           include_docs=False):
    """
    Retrouve les `k` meilleurs éléments visibles par `user`.

    `include_docs=True` ajoute le CORPUS SYSTÈME — la doc de WAMA (`docs_corpus.py`), gardée par
    le prédicat du lecteur de docs. FAUX par défaut, et ce défaut compte : ces fragments ne sont
    ni des souvenirs ni des documents d'utilisateur, ils ne se mêlent donc à un rappel que si
    l'appelant les NOMME. `rag_niveaux` ne les concerne pas (ce n'est pas un niveau de partage).

    ⚠ `semantic=False` force le LEXICAL SEUL et ne touche pas au GPU (aucun embedding de la
    requête). Même motivation que `remember(embed=False)` : un test, ou un contexte où le GPU
    ne doit pas être sollicité, doit pouvoir rappeler sans charger de modèle.

    HYBRIDE — vecteur (pgvector, cosinus) ET lexical (full-text FR), fusionnés par RRF. Le
    lexical n'est pas un luxe : il rattrape les identifiants exacts (`model_key`, nom de
    fichier, code projet) que le vectoriel manque parce qu'ils n'ont pas de voisinage
    sémantique. Fusion par RRF et non par max ni somme pondérée — l'évaluation memorywire
    montre que RRF tient sous injection adverse en rang 0, là où `max` s'effondre.

    Si l'embedder est indisponible, le rappel se poursuit en LEXICAL SEUL (dégradé, pas cassé).
    """
    from .embed import embed_query

    if not (query or '').strip():
        return []

    # `resident=True` : on DEMANDE au gouverneur de garder l'embedder chargé entre deux rappels.
    # Sans cela, chaque rappel sémantique repaie ~5 s de chargement — l'hybride devient alors
    # coûteux SANS être plus rapide au 2e appel, ce qui vide l'arbitrage de son sens. Le
    # gouverneur reste seul juge, et refuse dès que la VRAM est demandée ailleurs. Une REQUÊTE se
    # vectorise avec son instruction (`embed_query`), un document nu.
    vecteur = embed_query(query, resident=resident) if semantic else None

    # ⚠ UNE liste PAR RANKER, pas une par (ranker × source). RRF classe sur le RANG : fusionner
    # quatre listes séparées faisait qu'une PETITE liste hors-sujet pesait autant qu'une grande
    # liste pertinente — avec 3 souvenirs approuvés seulement, le plus proche d'entre eux était
    # « rang 1 » comme le meilleur fragment, alors qu'il était à 0.73 de distance contre 0.46.
    # Mesuré le 2026-08-21 : « anonymisation des données personnelles » remontait deux souvenirs
    # de conversion de fichier. Souvenirs et fragments doivent concourir DANS le même ranker,
    # départagés par leur score réel — pas être fusionnés après coup à rang égal.
    cand_vect, cand_lex = [], []
    if include_memory:
        base = _visible_memory(user, kinds=kinds, subject=subject)
        cand_vect += [(d, 'memory', o) for d, o in _by_vector(base, vecteur)]
        cand_lex += [(r, 'memory', o) for r, o in _by_lexical(base, query)]
    if include_rag:
        base = _visible_rag(user, rag_niveaux)
        cand_vect += [(d, 'rag', o) for d, o in _by_vector(base, vecteur)]
        cand_lex += [(r, 'rag', o) for r, o in _by_lexical(base, query)]
    if include_docs:
        from .docs_corpus import visible_chunks
        base = visible_chunks(user)
        cand_vect += [(d, 'docs', o) for d, o in _by_vector(base, vecteur)]
        cand_lex += [(r, 'docs', o) for r, o in _by_lexical(base, query)]

    cand_vect.sort(key=lambda t: t[0])              # distance : plus PETIT = plus proche
    cand_lex.sort(key=lambda t: -t[0])              # rang lexical : plus GRAND = meilleur

    listes = [('vecteur', cand_vect[:CANDIDATS_PAR_RANKER]),
              ('lexical', cand_lex[:CANDIDATS_PAR_RANKER])]
    return _readable(_rrf_fusion(listes), k)


def _tie_to_what_was_read(item) -> None:
    """Un souvenir écrit pendant un travail qui a lu du PROTÉGÉ en est tiré : la protection le suit."""
    from wama.common.models import LineageLink
    from wama.common.services.protection import tie
    from wama.common.services.protection_context import bearers
    if bearers():
        tie(item, LineageLink.RELATION_MEMORY, item.user, gesture='protection.memory')


def _readable(hits, k) -> list:
    """Les `k` premiers que le modèle qui rappelle peut lire : un souvenir ou un document PROTÉGÉ ne va pas à
    un modèle au-delà du souverain, et borne sinon la suite du travail (`services/protection_context`)."""
    from django.db.models import Q

    from wama.common.models import RagDocument
    from wama.common.services.protection_context import admit
    chunks = [h.obj for h in hits if h.source not in ('memory', 'docs')]
    where = Q(pk__in=[])
    for owner in {c.user_id for c in chunks}:
        where |= Q(user_id=owner, source_id__in={c.source_id for c in chunks if c.user_id == owner})
    documents = {(d.user_id, d.source_id): d for d in RagDocument.objects.filter(where)} if chunks else {}
    kept = []
    for start in range(0, len(hits), k or 1):
        batch = hits[start:start + k]
        carriers = {id(h): h.obj if h.source == 'memory' else documents.get((h.obj.user_id, h.obj.source_id))
                    for h in batch if h.source != 'docs'}
        readable = {id(c) for c in admit(c for c in carriers.values() if c is not None)}
        kept += [h for h in batch if carriers.get(id(h)) is None or id(carriers[id(h)]) in readable]
        if len(kept) >= k:
            break
    return kept[:k]


def _visible_memory(user, *, kinds=None, subject=None):
    """Souvenirs ACTIFS et visibles : approuvés, non invalidés, dans le scope de `user`."""
    from django.utils import timezone

    from ..models import MemoryItem, scoped_visible_q

    qs = MemoryItem.objects.filter(scoped_visible_q(user))
    # Les trois filtres qui font la gouvernance. Les retirer « pour déboguer » exposerait des
    # sorties LLM non validées comme si c'étaient des faits — ne jamais les rendre optionnels.
    qs = qs.filter(approved_at__isnull=False)
    qs = qs.filter(_q_valid(timezone.now()))
    qs = qs.filter(superseded_by__isnull=True)
    if kinds:
        qs = qs.filter(kind__in=list(kinds))
    if subject:
        qs = qs.filter(subject=subject)
    return qs


def _q_valid(maintenant):
    """`Q` des souvenirs dont la fenêtre de validité couvre `maintenant`."""
    from django.db.models import Q
    return Q(valid_to__isnull=True) | Q(valid_to__gt=maintenant)


def _visible_rag(user, niveaux=None):
    """
    Fragments RAG rappelables par `user`, restreints aux `niveaux` demandés.

    `None` = tout le visible (`scoped_visible_q`, comme avant). Un ensemble = SEULEMENT ces
    niveaux : choisir `{'unit'}` exclut ses propres documents privés — c'est voulu, l'utilisateur
    a demandé « le RAG du labo », pas « le mien plus celui du labo ». Vide = rien.
    """
    from ..models import RagChunk, scoped_visible_q

    if niveaux is None:
        visible = RagChunk.objects.filter(scoped_visible_q(user) | _q_shared_in_person(user))
    else:
        visible = RagChunk.objects.filter(_q_levels(user, set(niveaux)))
    return visible.exclude(_q_set_aside_by(user))


def _q_set_aside_by(user):
    """`Q` des fragments des documents d'AUTRES comptes que `user` a RETIRÉS de son rappel — le
    geste « Retirer de ma file » d'une card reçue (`reception.hide` sur l'ancre `RagDocument`,
    2026-12-01). Ce qu'on vous partage entre dans votre rappel ; vous gardez la main sur ce qui y
    reste. Le document et le RAG de son auteur : intacts."""
    from django.db.models import Exists, OuterRef, Q

    from ..models import RagDocument, ReceivedEntry

    if not getattr(user, 'is_authenticated', False):
        return Q(pk__in=[])
    hidden = ReceivedEntry.objects.filter(recipient=user, object_type=RagDocument._meta.label,
                                          hidden_at__isnull=False).values('object_id')
    return Q(Exists(RagDocument.objects.filter(
        pk__in=hidden, user_id=OuterRef('user_id'), source_id=OuterRef('source_id'))))


def _q_shared_in_person(user):
    """`Q` des fragments des documents partagés à `user` EN PERSONNE (2026-12-01) : la ligne
    `ObjectGrant` vise l'ANCRE du document (`RagDocument`), qui survit à un redécoupage ; les
    fragments s'y rattachent par (auteur, `source_id`). C'est la branche que `scoped_visible_q`
    ajoute pour un `model` — ici lue au document, faute de ligne à viser dans les fragments."""
    from django.db.models import Exists, OuterRef, Q

    from ..models import ObjectGrant, RagDocument

    if not getattr(user, 'is_authenticated', False):
        return Q(pk__in=[])
    return Q(Exists(RagDocument.objects.filter(
        pk__in=ObjectGrant.visible_ids_for(user, RagDocument),
        user_id=OuterRef('user_id'), source_id=OuterRef('source_id'))))


def _q_levels(user, niveaux):
    """`Q` des niveaux demandés : chaque niveau est LA branche du filtre commun
    (`models.scope_branches`, celles que `scoped_visible_q` réunit), prise telle quelle — elle
    recopiait les branches jusqu'au 2026-12-07 (écart 7 de `WAMA_COLLABORATION §4.8`)."""
    from django.db.models import Q

    from ..models import scope_branches

    branches = scope_branches(user, owner_field='user')
    q = Q(pk__in=[])                                  # rien par défaut : niveaux vide = vide
    if 'user' in niveaux and 'owner' in branches:
        # « Mon RAG » : mes documents, et ceux qu'on m'a partagés à MOI, nommément — lus à l'ANCRE
        # du document (`_q_shared_in_person`), les fragments n'ayant pas de ligne à viser.
        q |= branches['owner'] | _q_shared_in_person(user)
    for level in ('unit', 'project', 'public'):          # même nom de niveau, même branche
        if level in niveaux and level in branches:
            q |= branches[level]
    return q


def _by_vector(queryset, vecteur):
    """
    Candidats `(distance, objet)` par distance cosinus, SEUILLÉS. Vide si pas de vecteur.

    ⚠ Le seuil n'est pas un réglage de confort : sans lui la recherche vectorielle rend toujours
    `k` voisins, si lointains soient-ils, et le rappel répond du plausible au lieu de ne rien
    répondre. Cf. `SEUIL_VECTORIEL` pour la mesure qui fixe la valeur.
    """
    if vecteur is None:
        return []
    try:
        from pgvector.django import CosineDistance

        from .embed import vectorized_q
        # Les seules lignes de l'embedder COURANT : pendant une bascule, celles de l'ancien vivent
        # dans un autre espace — leur distance à cette requête ne voudrait rien dire.
        qs = (queryset.filter(vectorized_q())
                      .annotate(_dist=CosineDistance('embedding', vecteur))
                      .filter(_dist__lte=SEUIL_VECTORIEL)
                      .order_by('_dist')[:CANDIDATS_PAR_RANKER])
        return [(o._dist, o) for o in qs]
    except Exception:
        logger.warning('[memory] recherche vectorielle indisponible — lexical seul', exc_info=True)
        return []


def _by_lexical(queryset, query):
    """
    Candidats par recherche plein texte française.

    Configuration `french` : sans elle, Postgres n'applique ni le stemming ni les mots vides du
    français, et « transcriptions corrigées » ne retrouverait pas « transcription corrigée ».
    """
    try:
        from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector

        vecteur = SearchVector('content', config='french')
        # ⚠ OU, PAS ET. `SearchQuery(phrase)` utilise `plainto_tsquery`, qui exige que TOUS les
        # termes soient présents dans le MÊME fragment. Une question en langage naturel — « que
        # disent mes entretiens sur le consentement ? » — n'a alors AUCUNE chance : elle
        # réclamerait « disent » ET « entretiens » ET « consentement » côte à côte. Mesuré le
        # 2026-08-21 : la phrase rendait 0 là où le seul mot « consentement » rendait 8.
        # En OU, chaque terme contribue et le RANG fait le tri — c'est le rang qui distingue le
        # fragment pertinent, pas la conjonction. Les mots vides sont écartés par le
        # dictionnaire français lui-même, on n'en tient donc pas de liste.
        termes = [t for t in re.split(r'\W+', query) if len(t) > 2]
        if not termes:
            return []
        requete = SearchQuery(termes[0], config='french')
        for t in termes[1:]:
            requete = requete | SearchQuery(t, config='french')
        # ⚠ SEUIL, ET NON `> 0`. Quand AUCUN terme de la requête n'est connu du dictionnaire,
        # Postgres rend un rang PLANCHER de 1e-20 — sur TOUTES les lignes. Or 1e-20 > 0 : le
        # filtre laissait donc tout passer. Mesuré le 2026-08-21 : « xyzzy quuxbaz » ramenait
        # les 939 fragments, et le Hook B injectait du contexte hors-sujet dans un prompt sans
        # la moindre correspondance — le mode d'échec qu'on reproche aux RAG opaques.
        # Le seuil sépare proprement : un vrai appariement note ≥ 0.06 sur ce corpus, le
        # plancher vaut 1e-20 — six ordres de grandeur d'écart avec 1e-6.
        # (Le filtre `@@` via une 2e annotation donne EXACTEMENT les mêmes résultats — vérifié
        # sur 4 requêtes — mais chaîner deux annotations sur la même queryset la vidait ; une
        # seule annotation est plus simple et plus sûre.)
        qs = (queryset.annotate(_rank=SearchRank(vecteur, requete))
                      .filter(_rank__gte=SEUIL_LEXICAL)
                      .order_by('-_rank')[:CANDIDATS_PAR_RANKER])
        return [(o._rank, o) for o in qs]
    except Exception:
        logger.warning('[memory] recherche lexicale indisponible', exc_info=True)
        return []


def _rrf_fusion(listes):
    """
    Reciprocal Rank Fusion : score = Σ 1/(RRF_K + rang). Puis majoration par la saillance.

    On fusionne sur (source, pk) et non sur l'objet : un même souvenir remonté par les deux
    rankers doit CUMULER, c'est tout l'intérêt de la fusion.
    """
    scores, objets, rangs, sources = {}, {}, {}, {}
    for nom_ranker, resultats in listes:
        for rang, (_score, source, obj) in enumerate(resultats):
            cle = (source, obj.pk)
            scores[cle] = scores.get(cle, 0.0) + 1.0 / (RRF_K + rang + 1)
            objets[cle] = obj
            sources[cle] = source
            rangs.setdefault(cle, {})[nom_ranker] = rang + 1

    hits = []
    for cle, score in scores.items():
        obj = objets[cle]
        # La saillance ne s'applique qu'aux souvenirs : un fragment RAG n'a pas de vécu
        # d'utilisateur derrière lui, seulement un document.
        saillance = getattr(obj, 'salience', 0.0) or 0.0
        hits.append(Hit(obj, cle[0], score * (1 + POIDS_SAILLANCE * saillance), rangs[cle]))
    hits.sort(key=lambda h: h.score, reverse=True)
    return hits


# ──────────────────────────────────────────────────────────── reindex ────────

def reindex(*, lot=64, limite=None, modeles_obsoletes=False, dry_run=False, user=None):
    """
    Calcule les vecteurs manquants, PAR LOT. Rend un résumé `{...}`.

    C'est le complément OBLIGATOIRE de `remember(embed=False)` : sans lui, une écriture sans
    vecteur resterait introuvable en sémantique pour toujours. Les deux vont ensemble — écrire
    d'abord (jamais bloquant, jamais sur le GPU), vectoriser ensuite (par lot, quand la machine
    est libre).

    ⚠ SEUL ENDROIT où la mémoire sollicite le GPU en volume. À déclencher explicitement (commande
    ou tâche), jamais dans le chemin d'une requête utilisateur : la règle d'exploitation de ce
    poste interdit les chargements Ollama enchaînés hors action explicite.

    `modeles_obsoletes=True` reprend AUSSI les lignes vectorisées par un autre modèle — c'est ce
    qui rend une bascule d'embedder possible sans corrompre la colonne : les deux espaces
    vectoriels ne cohabitent que le temps du réindex, et on sait lesquels restent à refaire.

    `user` : ne vectoriser que les lignes de CE compte — le bouton « Vectoriser maintenant » de
    « Mon RAG » (2026-10-16) ; sans lui, tout ce qui attend (commande, lot nocturne).
    """
    from ..models import MemoryItem, RagChunk
    from .embed import (EMBEDDING_MODEL, unload, embed_batch, embedder_available,
                        release, reserve, residency_allowed)

    #: Résidence tenue PENDANT le réindex — cf. `embed_batch`. Décharger entre chaque lot
    #: imposerait ~15 cycles charge/décharge sur 940 éléments, et c'est un enchaînement de
    #: chargements qui a précédé le crash du 2026-08-20. On décharge UNE fois, à la fin.
    #: ⚠ MAIS c'est le GOUVERNEUR qui autorise, pas cette constante : si la VRAM est prise,
    #: on retombe sur le déchargement par lot — plus lent, jamais concurrent d'un traitement.
    RESIDENCE_REINDEX = '5m'

    resume = {'embedder_available': embedder_available(), 'traites': 0, 'echecs': 0,
              'restants': 0, 'dry_run': dry_run}
    if not resume['embedder_available']:
        # On ne tente rien : sans le modèle, chaque lot partirait en timeout puis en `[]`, et on
        # aurait dépensé une série d'appels réseau pour rien.
        logger.warning("[memory] reindex : embedder indisponible (modèle tiré ? Ollama démarré ?)")
        return resume

    # ── Le GOUVERNEUR décide de la résidence, pas ce module ────────────────────────────
    # `effective_free_gb()` déduit ce que les AUTRES process ont réservé sans l'avoir encore
    # alloué : un job imager qui s'apprête à prendre 16 Go est donc vu AVANT qu'il n'alloue.
    # Refus ⇒ on retombe sur le déchargement par lot : plus lent, mais jamais en concurrence
    # avec un traitement utilisateur. L'incertitude ne se résout jamais en occupant.
    autorisee, pourquoi = (False, 'dry-run') if dry_run else residency_allowed()
    resume['residence'] = f"{'accordée' if autorisee else 'refusée'} ({pourquoi})"
    keep_alive = RESIDENCE_REINDEX if autorisee else '0'
    if autorisee:
        reserve()

    from django.db.models import Q

    from .embed import vectorized_q
    manquant = ~vectorized_q() if modeles_obsoletes else Q(embedding__isnull=True)

    for modele in (MemoryItem, RagChunk):
        qs = modele.objects.filter(manquant)
        if user is not None:
            qs = qs.filter(user=user)
        qs = qs.order_by('pk')
        resume['restants'] += qs.count()
        if dry_run:
            continue
        traites_ici = 0
        while True:
            if limite is not None and resume['traites'] >= limite:
                break
            paquet = list(qs[:lot])
            if not paquet:
                break
            vecteurs = embed_batch([o.content for o in paquet], keep_alive=keep_alive)
            if not vecteurs:
                # Lot perdu : on ARRÊTE au lieu de boucler. Les lignes restent sans vecteur (elles
                # seront reprises au prochain passage) — insister ferait tourner à vide.
                resume['echecs'] += len(paquet)
                logger.warning('[memory] reindex : lot de %s échoué, arrêt', len(paquet))
                break
            for obj, vec in zip(paquet, vecteurs):
                obj.embedding = vec
                obj.embedding_model = EMBEDDING_MODEL
            modele.objects.bulk_update(paquet, ['embedding', 'embedding_model'])
            traites_ici += len(paquet)
            resume['traites'] += len(paquet)
        if traites_ici:
            logger.info('[memory] reindex : %s %s vectorisés', traites_ici, modele.__name__)
    if not dry_run:
        resume['restants'] = max(0, resume['restants'] - resume['traites'])
        # Point final OBLIGATOIRE : la résidence tenue pendant l'opération ne doit pas lui
        # survivre. Sans ce déchargement, on aurait remplacé 15 cycles par un squat de VRAM.
        # ⚠ Les DEUX gestes, toujours ensemble : `unload()` libère la VRAM (Ollama),
        # `release()` retire la ligne du registre (comptabilité). N'en faire qu'un laisserait
        # soit un modèle en VRAM que personne ne sait là, soit une réservation fantôme qui
        # ferait refuser de la place à un autre process pour rien.
        if resume['traites']:
            resume['decharge'] = unload()
        if autorisee:
            release()
    return resume


# ───────────────────────────────────────────────────────────── forget ────────

def forget(item, *, reason='', hard=False, at=None):
    """
    Invalide un souvenir — `valid_to = maintenant`. Il cesse d'être rappelé, sans disparaître.

    ⚠ `hard=True` SUPPRIME définitivement et n'est justifié QUE par une obligation légale
    (effacement RGPD). Dans tous les autres cas l'invalidation suffit : détruire la ligne
    détruirait aussi la trace de ce qui était tenu pour vrai, donc toute possibilité d'audit.
    """
    from django.utils import timezone

    if item is None:
        return None
    if hard:
        logger.warning('[memory] SUPPRESSION DURE du souvenir #%s (motif : %s)',
                       item.pk, reason or 'non précisé')
        item.delete()
        return None
    item.valid_to = at or timezone.now()
    if reason:
        # Le motif rejoint le contenu plutôt qu'un champ dédié : il fait partie de l'histoire du
        # souvenir, et un champ de plus ne serait lu par personne.
        item.content = f"{item.content}\n\n[invalidé : {reason}]"
    item.save(update_fields=['valid_to', 'content', 'updated_at'])
    if item.approved_at is None:        # il attendait : il quitte la file de revue
        announce_review(item, born=False)
    return item


# ────────────────────────────────────────────────────────────── merge ────────

def merge(items, *, seuil=0.92):
    """
    PROPOSE de fusionner des souvenirs proches. N'ÉCRIT RIEN.

    Rend une liste de propositions `{'garder': item, 'fusionner': [items], 'similarite': float}`.
    Appliquer une fusion est un geste humain (`apply_fusion`) — doctrine « propose-cite-tu-
    valides » : une fusion automatique qui se trompe efface un souvenir qu'on ne peut pas
    reconstruire, et personne ne s'en apercevra.
    """
    items = [i for i in (items or []) if i is not None]
    propositions = []
    vus = set()
    for i, ref in enumerate(items):
        if ref.pk in vus or ref.embedding is None:
            continue
        proches = []
        for autre in items[i + 1:]:
            if autre.pk in vus or autre.embedding is None:
                continue
            sim = _cosine(ref.embedding, autre.embedding)
            if sim >= seuil:
                proches.append((autre, sim))
        if proches:
            vus.update(a.pk for a, _ in proches)
            vus.add(ref.pk)
            propositions.append({
                'garder': ref,
                'fusionner': [a for a, _ in proches],
                'similarite': min(s for _, s in proches),
            })
    return propositions


def apply_fusion(proposition, *, par_utilisateur):
    """
    Applique UNE proposition de `merge()`. Réservé à un geste humain explicite.

    Les souvenirs fusionnés sont CHAÎNÉS (`superseded_by`), pas supprimés : la fusion reste
    réversible et l'historique lisible.
    """
    from django.utils import timezone

    garder = proposition['garder']
    for item in proposition['fusionner']:
        item.superseded_by = garder
        item.valid_to = timezone.now()
        item.save(update_fields=['superseded_by', 'valid_to', 'updated_at'])
    logger.info('[memory] fusion appliquée par %s : #%s absorbe %s',
                par_utilisateur, garder.pk, [i.pk for i in proposition['fusionner']])
    return garder


def _cosine(a, b):
    import numpy as np
    va, vb = np.asarray(a, dtype='float32'), np.asarray(b, dtype='float32')
    na, nb = np.linalg.norm(va), np.linalg.norm(vb)
    return 0.0 if not na or not nb else float(va.dot(vb) / (na * nb))


# ───────────────────────────────────────────────────────────── expire ────────

def expire(*, jours_non_approuve=90, dry_run=True):
    """
    Applique les politiques de rétention. Rend un résumé `{...}`.

    ⚠ N'ATTEINT JAMAIS UN SOUVENIR APPROUVÉ. Règle directe de l'incident du 2026-08-19, où une
    purge ciblée a détruit 13 évaluations LLM (GPU dépensé pour rien) : ce qui a été validé par
    un humain ne sort que par un geste humain. Seuls partent les brouillons jamais validés —
    et `dry_run=True` par défaut, pour qu'une purge soit toujours un choix, jamais un défaut.
    """
    from datetime import timedelta

    from django.utils import timezone

    from ..models import MemoryItem

    limite = timezone.now() - timedelta(days=jours_non_approuve)
    candidats = MemoryItem.objects.filter(approved_at__isnull=True, created_at__lt=limite)
    n = candidats.count()
    resume = {'non_approuves_expirables': n, 'jours': jours_non_approuve, 'applique': False}
    if n and not dry_run:
        candidats.delete()
        resume['applique'] = True
        logger.info('[memory] expire() : %s brouillons non approuvés purgés (>%s j)',
                    n, jours_non_approuve)
    return resume


# ─────────────────────────────────────────────────────────── approve ─────────

def approve(item, *, par, visibility=None, scope_org_unit=None, scope_project=None):
    """
    LE GESTE DE VALIDATION HUMAINE — ajouté le 2026-09-09, et son absence était le trou.

    `WAMA_MEMORY §6` exige depuis le premier jour que tout écrit LLM soit validé par un humain.
    Mesuré le 2026-09-09 : **aucun chemin d'approbation n'existait dans le dépôt** — ni ici, ni
    en admin, ni en vue. La règle était écrite, la file se remplissait (25 souvenirs importés de
    `memory.json`), et le seul moyen de la vider était un `manage.py shell`. *Une gouvernance
    sans surface de validation n'est pas une gouvernance, c'est un cul-de-sac.*

    ⚠ APPROUVER SANS REPOSITIONNER NE SUFFIT PAS, et c'est le piège que `dev_ai.py` avait déjà
    documenté : ses souvenirs portent `user=NULL` + `private`, que `scoped_visible_q()` ne
    matche par AUCUNE de ses branches. Approuver seul les laisserait donc invisibles — le
    relecteur croirait avoir agi. D'où `visibility` dans la MÊME signature : le geste est
    « je valide ET je décide de la portée », en un seul acte, ou il ne sert à rien.

    `par` est OBLIGATOIRE : « approuvé par personne » est exactement le trou par lequel une
    sortie LLM entrerait comme un fait (même garde que `remember()`).

    QUI valide QUOI (décision de Fabien, 2026-11-25, `WAMA_HARNESS §9` plan du 18/11, E1) : un
    administrateur valide tout et décide de la portée ; le PROPRIÉTAIRE valide son souvenir
    PRIVÉ, qui reste privé — le partager reste une validation d'administrateur. La règle est
    `review_queue` : ce qu'un compte voit à valider est ce qu'il peut valider.

    Rend le `MemoryItem` mis à jour, ou `None` si le geste est refusé.
    """
    from django.db import transaction
    from django.utils import timezone

    from wama.accounts.permissions import is_admin_tier

    from ..models import MemoryItem, ScopedVisibility

    if item is None or par is None or not getattr(par, 'is_authenticated', False):
        logger.warning('[memory] approve() sans approbateur authentifié — refusé')
        return None
    # La file de `par` dit ce qu'il peut valider — un administrateur compris depuis le
    # 2026-12-01 : le souvenir privé d'un autre compte n'est plus dans sa file, donc plus à lui.
    if not review_queue(par).filter(pk=item.pk).exists():
        logger.warning("[memory] approve() : #%s n'est pas dans la file de %s — refusé",
                       item.pk, getattr(par, 'username', par))
        return None
    if not is_admin_tier(par) and visibility not in (None, ScopedVisibility.VIS_PRIVATE):
        logger.warning("[memory] approve() : %s ne valide que son souvenir privé, sans le "
                       "partager — refusé (#%s)", getattr(par, 'username', par), item.pk)
        return None

    # La PORTÉE décidée par l'administrateur passe par le partage commun (décision de Fabien,
    # 2026-12-02) : `sharing.moderate_scope` — la portée nettoyée de sa cible précédente, une unité
    # ou un projet exigés (une visibilité d'unité sans unité resterait invisible), et sa mémoire
    # datée (`ObjectGrant`, accordée par lui), comme son jumeau le document du RAG. Jusque-là
    # `approve` écrivait les colonnes lui-même : ni date de partage, ni cible effacée au changement.
    # Un compte qui valide son souvenir privé ne pose rien : il reste privé.
    # Portée et validation en UN acte : l'une sans l'autre laisserait un souvenir partagé non
    # validé, ou validé sans la portée demandée.
    from ..services.sharing import RefusDePartage, moderate_scope
    try:
        with transaction.atomic():
            if visibility is not None and is_admin_tier(par):
                moderate_scope(par, item, visibility,
                               org_unit_id=getattr(scope_org_unit, 'pk', scope_org_unit),
                               project_id=getattr(scope_project, 'pk', scope_project))
            item.approved_at = timezone.now()
            item.approved_by = par
            item.save(update_fields=['approved_at', 'approved_by'])
    except RefusDePartage as refusal:
        logger.warning('[memory] approve() : portée refusée (#%s) — %s', item.pk, refusal)
        return None
    except Exception:
        logger.exception('[memory] approbation impossible')
        return None
    logger.info('[memory] souvenir #%s approuvé par %s (visibilité=%s)',
                item.pk, getattr(par, 'username', par), item.visibility)
    announce_review(item, born=False)
    return item


# ──────────────────────────────────────────────────────── file de revue ───────

def settle_kept(item, *, par, scope: str = '') -> None:
    """Le souvenir d'un compte supprimé, que `par` vient de garder en l'examinant (`accounts/closure_review`, 2026-12-30) :
    le garder le VALIDE, et un administrateur le porte au niveau choisi dans le même geste (`approve`) ; déjà validé, il ne
    change que de portée. Lève `RefusDePartage`."""
    from ..models import ScopedVisibility
    from ..services.sharing import RefusDePartage, moderate_scope, scope_parts
    visibility, target = scope_parts(scope)
    wide = visibility != ScopedVisibility.VIS_PRIVATE
    unit = target if visibility == ScopedVisibility.VIS_UNIT else None
    project = target if visibility == ScopedVisibility.VIS_PROJECT else None
    if item.approved_at is None:
        if approve(item, par=par, visibility=visibility if wide else None, scope_org_unit=unit, scope_project=project) is None:
            raise RefusDePartage("ce souvenir n'a pas pu être validé à cette portée")
    elif wide:
        moderate_scope(par, item, visibility, org_unit_id=unit, project_id=project)


def review_queue(user):
    """
    Les souvenirs que CE compte peut VALIDER — la règle, lue par la page, l'adresse de
    validation et `approve()`.

    - tout compte : SES souvenirs PRIVÉS en attente — ce que l'assistant a noté à sa demande
      (`remember_fact`) ou proposé à la fin d'un échange (`thread_proposals`). Décision de
      Fabien du 2026-11-25 (`WAMA_HARNESS §9`, E1) : avant elle, ce compte ne pouvait pas
      valider le souvenir qu'il avait lui-même demandé ;
    - un ADMINISTRATEUR, en plus : ce qui est PARTAGÉ (une portée autre que privée) ou porté au
      COMMUN (aucun propriétaire — les souvenirs importés, `user=NULL` + `private`, que
      `scoped_visible_q()` ne matche par aucune branche : scopée, la file serait vide et
      personne ne pourrait les valider). JAMAIS le souvenir privé d'un autre compte : décision
      de Fabien du 2026-12-01 (« l'admin ne devrait voir qu'un souvenir partagé ou porté au
      commun, pas tous les souvenirs de tous les utilisateurs ») — la file d'un administrateur
      montrait jusque-là tout, donc les propositions tirées des échanges privés des autres.

    ⚠ Ne jamais réutiliser ce chemin pour du RAPPEL : `_visible_memory` seul le garde.
    """
    from django.db.models import Q

    from wama.accounts.permissions import is_admin_tier

    from ..models import MemoryItem, ScopedVisibility

    # `valid_to` : un souvenir REJETÉ (invalidé, `forget` — geste `memories_reject`, 2026-12-01)
    # quitte la file ; sans ce filtre il y restait, et le rejet ne changeait rien à l'écran.
    pending = MemoryItem.objects.filter(approved_at__isnull=True, superseded_by__isnull=True,
                                        valid_to__isnull=True)
    if not getattr(user, 'is_authenticated', False):
        return pending.none()
    own = Q(user=user, visibility=ScopedVisibility.VIS_PRIVATE)
    if is_admin_tier(user):
        return pending.filter(own | Q(user__isnull=True)
                              | ~Q(visibility=ScopedVisibility.VIS_PRIVATE))
    return pending.filter(own)


# ──────────────────────────────────────────────────────── lister (surface) ────

def list_memories(user, *, en_attente=False):
    """
    Les souvenirs à AFFICHER — matière de la page « Mes souvenirs » (jumelle de « Mon RAG »).

    Deux listes, et elles ne répondent pas à la même question :

    - `en_attente=False` → **exactement ce que `recall()` peut rendre** : on réutilise
      `_visible_memory(user)`, jamais une requête parallèle. Si la page filtrait autrement, elle
      montrerait des souvenirs que l'assistant ne verra jamais — ou l'inverse — et on déboguerait
      une différence entre deux vérités au lieu d'une seule.
    - `en_attente=True` → la **FILE DE REVUE** : les non approuvés, que la gouvernance rend
      volontairement invisibles au rappel (`§6`). Sans surface, cette file est un cul-de-sac —
      c'est l'état mesuré le 2026-09-09 : 25 souvenirs y dorment depuis l'import de
      `memory.json`, et il fallait un `manage.py shell` pour les voir.

    ⚠ LA FILE DE REVUE D'UN ADMINISTRATEUR NE PASSE PAS PAR `scoped_visible_q`, ET C'EST
    DÉLIBÉRÉ — mais elle ne porte, en plus des siens, que ce qui est partagé ou porté au commun,
    jamais le souvenir privé d'un autre compte (2026-12-01) ; celle d'un autre compte ne porte
    que ses souvenirs privés (`review_queue`, la règle).
    Raison : les 25 souvenirs importés portent `user=NULL` + `visibility='private'`, que
    `scoped_visible_q()` ne matche par AUCUNE de ses branches (ni public, ni mien, ni unité, ni
    projet). Les scoper ici les rendrait tous invisibles et la page serait vide.
    ⚠⚠ Ce n'est PAS un contournement de la gouvernance : les trois filtres de `_visible_memory`
    gardent le RAPPEL, et le rappel n'est pas touché. Une file de revue qu'on ne peut pas lire
    n'est pas une garde, c'est un oubli. **Ne jamais réutiliser ce chemin pour du rappel.**

    ⚠ CE QUE LA PAGE VA RÉVÉLER, et qu'il faut traiter à la SOURCE : ces 25 lignes resteront
    irrécupérables même APRÈS approbation, puisque `scoped_visible_q` les exclut par construction.
    Le correctif est dans `memory/dev_ai.py` (écrire avec un propriétaire ou un scope d'unité),
    pas dans un assouplissement des filtres.

    Rend une liste de dicts prêts à rendre, du plus récent au plus ancien.
    """
    from ..models import MemoryItem

    from wama.common.services.sharing import scope_label
    if en_attente:
        qs = review_queue(user).order_by('-created_at')
    else:
        qs = _visible_memory(user).order_by('-created_at')
    qs = qs.select_related('user', 'scope_org_unit', 'scope_project')

    return [{
        'id': m.id,
        'kind': m.kind,
        'subject': m.subject,
        'content': m.content,
        'provenance': m.provenance,
        'source_app': m.source_app,
        'confidence': m.confidence,
        'cree_le': m.created_at,
        'approuve_le': m.approved_at,
        'niveau': m.visibility,
        # La portée dite par sa CIBLE (« LESCOT », « Projet X », « Public ») — la lecture de la
        # pastille d'une card (`sharing.scope_label`) ; '' s'il est privé.
        'portee': scope_label(m),
        'proprietaire': getattr(m.user, 'username', '') or '',
        # Un souvenir sans vecteur ne sort que du rappel LEXICAL : on l'affiche plutôt que de
        # le taire, même raison que `vectorises < fragments` sur la page RAG.
        'sans_vecteur': m.embedding is None,
    } for m in qs]
