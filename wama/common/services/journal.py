"""
Journal de l'utilisateur — agrégat transversal de ce qu'il a lancé dans WAMA.
Doc : `WAMA_MEMORY.md §9bis`.

PRINCIPE : AUCUNE LIGNE DANS LES APPS. Les sources ne sont pas déclarées une à une — elles sont
DÉRIVÉES de `detail_registry`, que chaque app alimente déjà dans son `apps.py`
(`register_app_detail` / `register_app_detail_spec`) pour l'inspecteur. Une app qui apparaît dans
l'inspecteur apparaît donc dans le journal, le jour où elle est écrite, sans qu'on y touche.
C'est la même dérivation que `WAMA_MECANISMES.md` fait depuis son registre : la donnée existe
déjà, on ne la ressaisit pas.

CE QUE ÇA ÉVITE : dix requêtes écrites à la main, qui divergeraient à la première app ajoutée.

⚠ CE N'EST PAS UNE 4e VUE DES DONNÉES. Le journal ne réinvente ni la card, ni la preview, ni
l'inspecteur : il ne rend qu'un rang minimal (titre, date, statut) et DÉLÈGUE le reste aux
endpoints transversaux existants — `/common/preview/<app>/<pk>/` et `/common/detail/<app>/<pk>/`.
Écrire ici un rendu d'item maison créerait la 4e vue qu'on veut éviter, et elle dériverait.

MONDES. `WAMA_DATA_WORLD.md` découpe WAMA en mondes (Médias, Data, Lab, Transversal). L'ajout
d'un monde reste une INSCRIPTION, pas une modification de ce module ni de la page :
`enregistrer_source()`, appelée par le `ready()` du monde. Depuis le 2026-09-28 le Lab
(cam_analyzer, face_analyzer : sessions d'analyse) et le Studio (exécutions de pipelines) sont
inscrits ; reste le monde Data. Ces sources n'ont pas d'inspecteur : leurs entrées mènent à l'app.

LE MONDE D'UNE SOURCE SE LIT, IL NE SE REÇOIT PLUS (2026-10-02, route §10.6 point 6.1). Chaque app
déclare son monde (`app_registry.app_world`) ; ce module en portait une seconde écriture — quatre
constantes, dont un monde `studio` qui n'existe pas au vocabulaire (`manifests/envelope.WORLDS`).
Le studio est `transverse` (décision n°9) : « Studio » est le libellé d'une APP, pas un monde.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from wama.common.models import PROCESS_STATUS_CHOICES

logger = logging.getLogger(__name__)

#: Monde du CONTRAT de l'inspecteur : `detail_registry` est celui des apps Médias. Il ne sert qu'à
#: une clé de ce registre qui n'est pas un identifiant d'app (`enhancer.audio`, second modèle de
#: l'enhancer) — une app, elle, déclare son monde.
MONDE_MEDIA = 'media'

#: Champs de date candidats, par ordre de préférence. `created_at` est la convention (11 apps
#: sur 12) ; `uploaded_at` est l'exception d'anonymizer. Détecter plutôt que déclarer évite une
#: table à tenir à jour — et une app qui n'aurait aucun de ces champs est SIGNALÉE, pas ignorée
#: en silence (un trou silencieux est la façon dont un journal devient faux).
CHAMPS_DATE = ('created_at', 'uploaded_at', 'added_at', 'date_created')

#: Début et fin d'EXÉCUTION portés par le modèle lui-même, détectés comme `CHAMPS_DATE`
#: (2026-09-28, calendrier). Le Lab les porte (`started_at`/`completed_at`), le transcriber pose
#: `finished_at` sur un import de résultat externe — une exécution que `RunOutcome` ne voit pas,
#: à raison (WAMA n'a rien produit). Sans eux, ces exécutions manquaient au calendrier.
START_FIELDS = ('started_at',)
END_FIELDS = ('finished_at', 'completed_at')

#: Sources hors `detail_registry` (autres mondes). Vide aujourd'hui — c'est le point d'extension.
_SOURCES_EXPLICITES: list = []

#: Mois en français. POURQUOI ICI et pas `{{ date|date:"F Y" }}` : `LANGUAGE_CODE = 'en-us'`
#: (settings:451), donc le filtre `date` rendait « August 2026 » sur une UI française (constaté au
#: navigateur le 2026-08-20). Basculer `LANGUAGE_CODE` corrigerait la cause mais changerait TOUTE
#: l'application (dates, admin, messages de validation) et empiéterait sur le chantier i18n
#: (ROADMAP §10.A) — un correctif local est le bon périmètre tant que ce chantier n'est pas fait.
_MOIS_FR = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin',
            'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')

#: Libellés d'état. Les 10 apps écrivent CHACUNE cette chaîne de `{% if %}` dans leur card v3
#: (ex. `enhancer/_enhancement_card.html:73`) — c'est une duplication réelle, à extraire au
#: prochain passage sur les cards. On ne l'aggrave pas ici : le libellé est calculé UNE fois, en
#: Python, et le gabarit n'en sait rien.
#: ⚠ Complété le 2026-09-17 (marche P2) : il manquait DEUX des six états du vocabulaire commun —
#: `AWAITING_RESOURCES` (existant depuis le 01/09) et `STALE`. Un état absent de cette table
#: tombait sur `s.capitalize()`, donc « Awaiting_resources » à l'écran. Les libellés viennent du
#: vocabulaire commun (`PROCESS_STATUS_CHOICES`), ils ne sont plus écrits deux fois.
_ETATS_FR = dict(PROCESS_STATUS_CHOICES)


@dataclass(frozen=True)
class SourceJournal:
    """Un modèle dont les items entrent au journal."""

    app: str
    monde: str
    model: type
    champ_date: str
    champ_user: str = 'user'
    start_field: str | None = None
    end_field: str | None = None

    @property
    def libelle_monde(self):
        from ..app_registry import world_label
        return world_label(self.monde)


def app_queue_url(app):
    """Page de file d'une app, `''` si elle n'en déclare pas.

    Cible du clic du journal ET du calendrier (2026-09-28) — un seul endroit, sinon les deux
    surfaces n'amèneraient pas au même endroit le jour où une app change de route. La route est
    celle de l'identité de l'app (`app_registry.app_identity` : catalogue, Lab, Studio).
    """
    from django.urls import NoReverseMatch, reverse

    from ..app_registry import app_identity

    url_name = app_identity(app)['url_name']
    if not url_name:
        return ''
    try:
        return reverse(url_name)
    except NoReverseMatch:
        return ''


def family_queue_url(family, model=None):
    """La page de file où vit un élément de la FAMILLE `family` (clé du `DetailRegistry`), `model`
    son modèle s'il est en main : celle de l'app (`app_queue_url`), sinon celle de l'app qui porte
    son modèle — une clé de domaine (`enhancer.audio`) est un onglet de l'enhancer, sans page à elle —,
    sinon la racine de son paquet. Lue par le lien d'une notification (`notifications._job_url`)
    et par l'échange de l'assistant (un lot lancé, les éléments au-delà des lignes suivies)."""
    url = app_queue_url(family) if family else ''
    if not url:
        if model is None and family:
            from ..utils.detail_registry import DetailRegistry
            entry = DetailRegistry.get(family)
            model = entry['model'] if entry else None
        if model is None:
            return ''
        url = app_queue_url(model._meta.app_label) or f'/{model._meta.app_label}/'
    # Une surface de DOMAINE (l'audio de l'enhancer) : la page de l'app sur CE domaine — sans
    # lui, la page s'ouvrait sur le domaine que le compte avait retenu (2026-11-17). L'adresse est
    # celle des liens de domaine de la page (`navigation.domain_links`), LUE, jamais recomposée.
    from wama.common.utils import app_modes
    from .navigation import domain_links
    owner = app_modes.surface_app(family) if family else ''
    served = app_modes.surface_domains(owner, family) if owner and owner != family else []
    if len(served) == 1:
        url = next((link['url'] for link in domain_links(owner, url) if link['id'] == served[0]), url)
    return url


def enregistrer_source(app, model, *, champ_date=None, champ_user='user'):
    """
    Ajoute une source hors `detail_registry` — point d'extension des mondes lab/data/transverse.

    À n'utiliser QUE pour un modèle qui n'a pas d'inspecteur : si l'app est dans
    `detail_registry`, elle est déjà au journal et l'inscrire ici la dupliquerait.
    Idempotent : un `ready()` rejoué n'inscrit pas deux fois la même source.

    Le monde est celui que l'app DÉCLARE (`app_registry.app_world`) : l'inscrire avant de
    déclarer son monde LÈVE — une source rangée par défaut dans un monde serait une réponse
    fausse que rien ne signale.
    """
    from ..app_registry import app_world
    monde = app_world(app)
    if monde is None:
        raise ValueError(f"[journal] {app!r} n'a pas déclaré son monde — appeler "
                         f"`register_surface` ou `register_app_world` avant `enregistrer_source`")
    champ_date = champ_date or _detecter_champ_date(model)
    if champ_date is None:
        logger.warning("[journal] %s sans champ de date connu — source ignorée", model.__name__)
        return
    if any(s.app == app and s.model is model for s in _SOURCES_EXPLICITES):
        return
    _SOURCES_EXPLICITES.append(SourceJournal(
        app=app, monde=monde, model=model, champ_date=champ_date, champ_user=champ_user,
        start_field=_detect_field(model, START_FIELDS), end_field=_detect_field(model, END_FIELDS)))
    from ..utils.queue_duplication import follow_deletions
    follow_deletions(model)


def element_model(app):
    """Le modèle dont une ligne est UNE card de `app`, pour un monde sans inspecteur (une session du Lab)."""
    return next((s.model for s in _SOURCES_EXPLICITES if s.app == app), None)


def _detect_field(model, candidates):
    names = {f.name for f in model._meta.get_fields() if hasattr(f, 'attname')}
    return next((c for c in candidates if c in names), None)


def _detecter_champ_date(model):
    return _detect_field(model, CHAMPS_DATE)


def sources():
    """
    Toutes les sources du journal. Dérivées de `detail_registry` + les inscriptions explicites.

    Une app sans champ `user` est ÉCARTÉE : le journal est personnel, et un modèle sans
    propriétaire ne peut être rattaché à personne.
    """
    from ..app_registry import app_world
    from ..utils.detail_registry import DetailRegistry

    trouvees = []
    for app, entree in DetailRegistry._registry.items():
        model = entree.get('model')
        if model is None:
            continue
        champs = {f.name for f in model._meta.get_fields() if hasattr(f, 'attname')}
        if 'user' not in champs:
            logger.debug('[journal] %s sans champ user — écartée', app)
            continue
        champ_date = _detecter_champ_date(model)
        if champ_date is None:
            logger.warning("[journal] %s (%s) n'a aucun champ de date connu (%s) — écartée. "
                           "Ajouter le champ au modèle ou l'inscrire via enregistrer_source().",
                           app, model.__name__, ', '.join(CHAMPS_DATE))
            continue
        trouvees.append(SourceJournal(app=app, monde=app_world(app) or MONDE_MEDIA, model=model,
                                      champ_date=champ_date,
                                      start_field=_detect_field(model, START_FIELDS),
                                      end_field=_detect_field(model, END_FIELDS)))
    return trouvees + list(_SOURCES_EXPLICITES)


@dataclass
class Entree:
    """Un item au journal. Volontairement MINCE — le détail vient des endpoints transversaux."""

    app: str
    monde: str
    pk: int
    date: object
    titre: str
    statut: str
    modele: str
    #: Chips méta GÉNÉRÉS du schéma params de l'app (`card_chips`) — jamais écrits ici.
    chips: list = None
    #: Histoire des gestes, quand `RunOutcome` en a (couche 2). Vide sinon — la ligne reste utile.
    gestes: list = None
    saillance: float = 0.0

    @property
    def app_label(self):
        from ..app_registry import app_identity
        return app_identity(self.app)['label'] or self.app

    @property
    def mois(self):
        """« août 2026 » — regroupement de la frise. Cf. `_MOIS_FR` pour le pourquoi."""
        return f'{_MOIS_FR[self.date.month - 1]} {self.date.year}'

    @property
    def statut_libelle(self):
        """
        État lisible. Vide UNIQUEMENT si le statut est inconnu — jamais pour un succès.

        ⚠ Ne PAS utiliser `common/_card_state.html` ici : ce partial (v1/v2) ne rend **rien**
        pour `SUCCESS`, ce qui va dans une file d'app (la bordure et l'aperçu de la card disent
        déjà la réussite) mais rendait au journal une colonne État VIDE, indiscernable de
        « inconnu » — constaté au navigateur le 2026-08-20 sur 3 items sur 25. Les cards v3 des
        apps n'utilisent pas ce partial non plus : elles rendent `wama-status-dot` + libellé.
        """
        from ..utils.detail_registry import normalize_status

        s = normalize_status(self.statut)
        return _ETATS_FR.get(s, s.capitalize() if s else '')

    @property
    def statut_normalise(self):
        """Statut canonique (alias résolus : DONE→SUCCESS…) — alimente `wama-status-dot[data-s]`."""
        from ..utils.detail_registry import normalize_status
        return normalize_status(self.statut)

    @property
    def url_app(self):
        """
        Page de file de l'app, où l'item vit vraiment. Vide si l'app n'a pas de route déclarée.

        C'est la CIBLE du clic — pas un volet réimplémenté ici. Combinée à
        `sessionStorage['wama_focus_card']`, elle amène l'utilisateur sur sa card, mise en
        évidence, avec TOUTES les actions de l'app disponibles. `wama-queue.js` documente
        lui-même ce passage inter-pages ; on ne réinvente rien.
        """
        return app_queue_url(self.app)

    @property
    def url_preview(self):
        """L'aperçu commun de l'élément (`DetailRegistry.preview_url`) : le crochet de
        l'inspecteur, qui en DÉRIVE l'endpoint de détail (`replace('/preview/', '/detail/')`) et
        remplit le volet droit. Vide hors du registre (Lab, Studio) : l'inspecteur reste vide pour
        ces entrées, le bouton mène à l'app."""
        from ..utils.detail_registry import DetailRegistry
        return DetailRegistry.preview_url(self.app, self.pk)


#: Tris du journal. Vocabulaire ALIGNÉ sur `_queue_toolbar.html` pour que le geste soit le même
#: partout — mais SANS `batches_first`/`singles_first`, qui n'ont pas de sens ici (le journal n'a
#: pas de batchs, il agrège des items de 12 apps).
TRIS = {'recent': 'Plus récent', 'oldest': 'Plus ancien', 'name': 'Nom'}

#: Filtres d'état, sur le statut NORMALISÉ (alias résolus). `draft` de la barre d'app est omis :
#: il se définit par rapport au total d'un batch, notion absente du journal.
STATUTS = {'all': 'Tous les statuts', 'PENDING': 'En attente', 'RUNNING': 'En cours',
           'SUCCESS': 'Terminé', 'FAILURE': 'Échec'}


def entrees(user, *, mondes=None, apps=None, depuis=None, jusqu_a=None, limite=50, offset=0,
            avec_gestes=True, tri='recent', statut='all', q='', also=()):
    """
    Rend `(liste d'Entree triée, total)`.

    `tri` ∈ `TRIS`, `statut` ∈ `STATUTS`, `q` = recherche texte sur le titre et l'app
    (`search_terms.matches`, `also` : ses traductions).

    ⚠ TRI INTER-MODÈLES EN PYTHON. Une union SQL sur 12 tables hétérogènes (colonnes et types
    différents) demanderait une vue matérialisée ou un `UNION ALL` construit à la main, qui se
    casserait à la première app ajoutée — exactement ce que ce module veut éviter. On tire donc
    de chaque source les `offset + limite` plus récents, on fusionne, on tranche. Le coût est
    borné par le nombre de sources × la profondeur demandée, pas par le volume total.
    À revoir si une source dépasse quelques dizaines de milliers de lignes par utilisateur.
    """
    if not getattr(user, 'is_authenticated', False):
        return [], 0

    q = (q or '').strip()
    filtre_actif = bool(q) or (statut and statut != 'all')

    # ⚠ Quand un filtre ou une recherche est actif, on ne peut PAS se limiter aux `offset+limite`
    # plus récents de chaque source : une correspondance peut se trouver n'importe où dans
    # l'historique, et la tronquer rendrait un résultat FAUX en silence. On charge donc tout —
    # tenable ici (207 items pour l'utilisateur le plus fourni, mesuré). À revoir au-delà de
    # quelques milliers d'items par personne : il faudra alors pousser le filtre en SQL, ce qui
    # suppose de connaître le champ texte de chaque modèle (aujourd'hui on lit `__str__`).
    besoin = None if filtre_actif else offset + limite
    candidats = []

    for src in sources():
        if mondes and src.monde not in mondes:
            continue
        if apps and src.app not in apps:
            continue
        qs = src.model.objects.filter(**{src.champ_user: user})
        if depuis is not None:
            qs = qs.filter(**{f'{src.champ_date}__gte': depuis})
        if jusqu_a is not None:
            qs = qs.filter(**{f'{src.champ_date}__lte': jusqu_a})
        qs = qs.order_by(f'-{src.champ_date}')
        for obj in (qs if besoin is None else qs[:besoin]):
            candidats.append((getattr(obj, src.champ_date), obj, src))

    if filtre_actif:
        candidats = [t for t in candidats if _retenu(t[1], t[2], statut, q, also)]
    total = len(candidats) if filtre_actif else _total_brut(user, mondes, apps, depuis, jusqu_a)

    # ⚠ ON TRIE ET ON TRANCHE **AVANT** DE FABRIQUER LES ENTRÉES. Fabriquer d'abord coûterait les
    # chips (donc des accès aux relations) sur ~sources × besoin objets pour n'en afficher que
    # `limite` : mesuré 73 requêtes SQL pour 20 lignes, ramené à ~26 en différant l'hydratation.
    # C'est la même règle que partout : ne payer que ce qu'on affiche.
    _trier(candidats, tri)
    tranche = candidats[offset:offset + limite]

    schemas = {}   # schéma params mémoïsé PAR APP — sinon une lecture de schéma par ligne
    page = [_vers_entree(obj, src, schemas) for _, obj, src in tranche]

    if avec_gestes and page:
        _hydrater_gestes(page, user)
    return page, total


def _statut_de(obj):
    """Statut normalisé d'un objet, quel que soit le nom du champ selon l'app."""
    from ..utils.detail_registry import normalize_status
    return normalize_status(getattr(obj, 'status', '') or getattr(obj, 'state', '') or '')


def _retenu(obj, src, statut, q, also=()):
    """Filtre d'état + recherche texte. Appliqué sur l'OBJET, avant toute hydratation coûteuse."""
    if statut and statut != 'all' and _statut_de(obj) != statut:
        return False
    if q:
        # `str(obj)` est la seule chaîne lisible commune à 12 modèles hétérogènes — la même que
        # le titre affiché, donc l'utilisateur cherche exactement ce qu'il voit. L'app est
        # incluse pour que « imager » retrouve ses items sans passer par le filtre d'app.
        from ..utils.search_terms import matches
        return matches(f'{obj} {src.app}', q, also)
    return True


def _total_brut(user, mondes, apps, depuis, jusqu_a):
    """Total SANS filtre — un COUNT par source, sans charger les objets."""
    total = 0
    for src in sources():
        if mondes and src.monde not in mondes:
            continue
        if apps and src.app not in apps:
            continue
        qs = src.model.objects.filter(**{src.champ_user: user})
        if depuis is not None:
            qs = qs.filter(**{f'{src.champ_date}__gte': depuis})
        if jusqu_a is not None:
            qs = qs.filter(**{f'{src.champ_date}__lte': jusqu_a})
        total += qs.count()
    return total


def _trier(candidats, tri):
    """Tri en place. `name` trie sur le titre affiché, pas sur un champ interne."""
    if tri == 'oldest':
        candidats.sort(key=lambda t: t[0])
    elif tri == 'name':
        candidats.sort(key=lambda t: str(t[1]).lower())
    else:                                   # 'recent' — défaut, et repli de tout tri inconnu
        candidats.sort(key=lambda t: t[0], reverse=True)


def _vers_entree(obj, src, schemas=None):
    """
    Fabrique l'entrée SANS rien demander à l'app.

    Le titre est `str(obj)` : chaque modèle Django a un `__str__`, c'est la seule information
    lisible qu'on puisse obtenir de N modèles hétérogènes sans écrire une ligne par app. Un
    titre médiocre est un défaut de `__str__` à corriger dans le modèle — au bon endroit, où il
    profitera aussi à l'admin et aux logs.
    """
    statut = getattr(obj, 'status', '') or getattr(obj, 'state', '') or ''
    return Entree(
        app=src.app,
        monde=src.monde,
        pk=obj.pk,
        date=getattr(obj, src.champ_date),
        titre=str(obj),
        statut=str(statut),
        modele=type(obj).__name__,
        chips=_chips(obj, src.app, schemas),
        gestes=[],
    )


def _chips(obj, app, schemas):
    """
    Chips méta via la brique commune — GÉNÉRÉS du schéma params, jamais écrits ici.

    Best-effort : une app dont le schéma n'est pas lisible perd ses chips, pas sa ligne.
    """
    if schemas is None:
        schemas = {}
    try:
        from ..utils.card_chips import chips_for
        from ..utils.param_schema import schema_for_app

        if app not in schemas:
            schemas[app] = schema_for_app(app) or []
        if not schemas[app]:
            return []
        return chips_for(obj, schemas[app]) or []
    except Exception:
        logger.debug('[journal] chips indisponibles pour %s', app, exc_info=True)
        return []


def _hydrater_gestes(page, user):
    """
    COUCHE 2 — accroche l'histoire des gestes (`RunOutcome`) aux entrées affichées.

    En UNE requête pour toute la page, pas une par ligne. Best-effort absolu : une erreur ici
    ne doit jamais faire disparaître le journal, dont les lignes sont déjà utiles sans gestes.
    """
    try:
        from django.db.models import Q

        from ..memory.project import _LIBELLES, _POIDS_SAILLANCE
        from ..models import RunOutcome
        from ..utils.app_modes import surface_app

        # Un fait range l'APP (`enhancer`), l'entrée du journal sa clé (`enhancer.audio`) : le
        # domaine se lit sur `object_type` (D1 du 2026-12-14).
        filtre = Q(pk__in=[])
        for e in page:
            filtre |= Q(app=surface_app(e.app), object_type=e.modele, object_id=e.pk)

        par_item = {}
        for r in RunOutcome.objects.filter(filtre, user=user).order_by('occurred_at'):
            par_item.setdefault((r.app, r.object_type, r.object_id), []).append(r.signal)

        for e in page:
            signaux = par_item.get((surface_app(e.app), e.modele, e.pk), [])
            if not signaux:
                continue
            vus, gestes = set(), []
            for s in signaux:
                if s in vus:
                    continue
                vus.add(s)
                n = signaux.count(s)
                libelle = _LIBELLES.get(s, s)
                gestes.append(f"{libelle} ({n} fois)" if n > 1 else libelle)
            e.gestes = gestes
            # Même formule que la projection — une seule définition de la saillance, sinon les
            # deux dériveraient et le journal contredirait la mémoire.
            e.saillance = min(1.0, sum(_POIDS_SAILLANCE.get(s, 0.0) for s in vus))
    except Exception:
        logger.warning('[journal] hydratation des gestes impossible', exc_info=True)


def compter_par_app(user, **kwargs):
    """Répartition par app — alimente les filtres de la page sans requête supplémentaire côté vue.
    `label` : le nom de l'app (`app_registry.app_identity`) — le filtre affichait sa CLÉ."""
    if not getattr(user, 'is_authenticated', False):
        return []
    lignes = []
    for src in sources():
        n = src.model.objects.filter(**{src.champ_user: user}).count()
        if n:
            lignes.append(_count_row(src, n))
    lignes.sort(key=_count_order)
    return lignes


def _count_row(src, total):
    """Une ligne de répartition — UNE forme pour `compter_par_app` et son agrégat."""
    from ..app_registry import app_identity
    return {'app': src.app, 'label': app_identity(src.app)['label'], 'monde': src.monde,
            'libelle_monde': src.libelle_monde, 'total': total}


def _count_order(row):
    return (-row['total'], row['app'])


def count_by_app_per_user():
    """`compter_par_app` pour TOUS les comptes d'un coup : `{user_id: [rows]}`, une requête
    agrégée par source au lieu d'une par source ET par compte (constellation des utilisateurs,
    2026-10-20). Mêmes lignes, même ordre que `compter_par_app` (`_count_row`, `_count_order`)."""
    from django.db.models import Count

    out = {}
    for src in sources():
        counted = (src.model.objects.exclude(**{f'{src.champ_user}__isnull': True})
                   .values(src.champ_user).annotate(n=Count('pk')).order_by())
        for row in counted:
            out.setdefault(row[src.champ_user], []).append(_count_row(src, row['n']))
    for per_app in out.values():
        per_app.sort(key=_count_order)
    return out
