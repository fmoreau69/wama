"""
Audit des licences — VUE DÉRIVÉE sur les registres, jamais un registre de plus.

POURQUOI DÉRIVÉE. Les licences vivent déjà dans les registres (`AIModel`, `Library`, `UserAsset`,
`SystemAsset`, et depuis le 2026-12-04 les jeux de données) et dans la couche manifeste. Un
« catalogue des licences » qui STOCKERAIT sa propre copie deviendrait un registre de plus à tenir à
jour, qui divergerait des autres — la maladie que la règle « un domaine, une source » combat ailleurs dans WAMA. Ce module
ne fait donc que LIRE et RECOUPER ; il n'a aucune écriture.

CE QU'IL RÉPOND, et qui n'était répondable nulle part avant le 2026-08-12 :
  • quelle est la clause la plus contraignante de tout ce que WAMA embarque ;
  • en publiant un résultat de l'app X, quelles licences ai-je traversées (app → modèles →
    librairies, via les `requires` des manifestes d'app) ;
  • qu'est-ce qui est non commercial ;
  • qu'est-ce que je dois citer — d'où l'insistance sur `author`, sans lequel une licence à
    attribution est une obligation qu'on ne peut pas tenir.

DEUX PARTIS PRIS, explicites parce qu'ils sont discutables.
  1. `inconnue` est classée PLUS contraignante que « non commerciale », pas moins. Une licence
     qu'on n'a pas établie ne permet rien tant qu'on ne l'a pas lue : la traiter comme neutre
     ferait passer un trou d'inventaire pour un feu vert.
  2. `other` (valeur rendue telle quelle par HuggingFace pour les licences maison — FLUX, LTX,
     Hunyuan…) est classée « à qualifier », pas « permissive ». Elle DOIT être ouverte à la main.
"""
from __future__ import annotations

import re
from collections import defaultdict

#: Familles, de la plus permissive à la plus contraignante. `rang` sert au « moins permissif ».
#: INTERDITE dépasse INCONNUE : une licence LUE qui ne concède aucun droit sur notre territoire
#: (cas Hunyuan : « excluding the territory of the European Union ») interdit plus sûrement
#: qu'une licence non lue — le trou d'inventaire laisse au moins l'espoir d'un feu vert.
PERMISSIVE, COPYLEFT_FAIBLE, COPYLEFT_FORT, NON_COMMERCIAL, A_QUALIFIER, INCONNUE, INTERDITE = range(7)

FAMILLES = {
    PERMISSIVE:       ('Permissive', 'Usage libre, y compris commercial.'),
    COPYLEFT_FAIBLE:  ('Copyleft faible', 'Redistribution des modifications de la brique elle-même.'),
    COPYLEFT_FORT:    ('Copyleft fort', 'Contamine l’œuvre dérivée ; AGPL couvre l’usage en réseau.'),
    NON_COMMERCIAL:   ('Non commerciale', 'Recherche et enseignement seulement.'),
    A_QUALIFIER:      ('À qualifier', 'Licence maison — à lire une par une.'),
    INCONNUE:         ('Inconnue', 'Non établie : ne permet rien tant qu’elle n’est pas lue.'),
    INTERDITE:        ('Interdite (territoire)', 'Lue : aucun droit concédé dans l’UE — ne pas utiliser.'),
}

#: Les registres que l'audit recoupe, et leur nom — lu par la page des licences (sa facette) et
#: par leur scène 3D (`license_scene`).
REGISTRES = {'model': 'Modèles', 'library': 'Librairies', 'media': 'Médias', 'service': 'Services',
             'dataset': 'Jeux de données'}


def registry_noun(registry: str) -> str:
    """Le nom d'UN élément d'un registre : « modèle » pour `model`, « jeu de données » pour `dataset`
    (dont le pluriel n'est pas qu'une lettre de plus)."""
    return 'jeu de données' if registry == 'dataset' else REGISTRES[registry][:-1].lower()


#: Ce qui tient lieu de licence pour un modèle SERVI par un service distant : les conditions
#: d'usage de ce service (`external_sources.ExternalSource.terms_url`). Le service gère la
#: licence des poids ; WAMA tient ses conditions (décision de Fabien, 2026-11-15).
SERVICE_TERMS = 'conditions du service'

#: Combien de licences de poids une ligne de service nomme avant de compter le reste.
WEIGHTS_SHOWN = 4

#: Identifiant normalisé → (famille, exige une attribution).
#: Table de DOMAINE (ce qu'une licence permet) : elle ne se dérive d'aucune donnée du dépôt,
#: contrairement aux listes de classes ou de spécialités qu'on a supprimées ailleurs.
_CATALOGUE = {
    'mit':                    (PERMISSIVE, True),
    'apache-2.0':             (PERMISSIVE, True),
    'bsd-3-clause':           (PERMISSIVE, True),
    'bsd-2-clause':           (PERMISSIVE, True),
    'bsd':                    (PERMISSIVE, True),
    'isc':                    (PERMISSIVE, True),
    'cc0-1.0':                (PERMISSIVE, False),
    'unlicense':              (PERMISSIVE, False),
    'etalab-2.0':             (PERMISSIVE, True),
    'openrail++':             (PERMISSIVE, True),
    'creativeml-openrail-m':  (PERMISSIVE, True),
    'mpl-2.0':                (COPYLEFT_FAIBLE, True),
    'lgpl-3.0':               (COPYLEFT_FAIBLE, True),
    'lgpl-2.1':               (COPYLEFT_FAIBLE, True),
    'gpl-3.0':                (COPYLEFT_FORT, True),
    'gpl-2.0':                (COPYLEFT_FORT, True),
    'agpl-3.0':               (COPYLEFT_FORT, True),
    'cc-by-4.0':              (PERMISSIVE, True),
    'cc-by-sa-4.0':           (COPYLEFT_FAIBLE, True),
    'cc-by-nc-4.0':           (NON_COMMERCIAL, True),
    'cc-by-nc-sa-4.0':        (NON_COMMERCIAL, True),
    'cc-by-nc-sa-3.0':        (NON_COMMERCIAL, True),  # 21 médias le portaient, comptés « à qualifier » (2026-11-25)
    'cc-by-nc-nd-4.0':        (NON_COMMERCIAL, True),
    'apple-amlr':             (NON_COMMERCIAL, True),
    'other':                  (A_QUALIFIER, True),
    # ── Licences maison QUALIFIÉES (lues une par une le 2026-08-21, textes éditeur) ──────────
    # Le classement « permissive » des community licenses suit le précédent OpenRAIL déjà dans
    # cette table : des restrictions d'usage existent, mais recherche ET commercial sont permis
    # à l'échelle d'un labo. Le détail (plafonds, attribution) se lit sur la page liée (`url`).
    'gemma-terms':            (PERMISSIVE, True),      # Gemma Terms of Use (Gemma ≤3) — usage policy Google
    'sam-license':            (PERMISSIVE, True),      # SAM License (Meta, SAM3) — pas de clause NC
    'higgs-community':        (PERMISSIVE, True),      # Boson Higgs Audio 2 — commercial < 100k utilisateurs/an
    'ltxv-open-weights':      (PERMISSIVE, True),      # LTXV Open Weights — gratuit < 10 M$ de CA annuel
    'minimax-music3-community': (PERMISSIVE, True),    # MiniMax-Music3 — PAS d'exclusion UE ; commercial < 20 M$ CA/an ; attribution UI + divulgation contenu machine-généré (LICENSING §2)
    'cpml-1.0':               (NON_COMMERCIAL, True),  # Coqui Public Model License — NC strict (Coqui dissoute)
    'flux-1-dev-non-commercial': (NON_COMMERCIAL, True),  # FLUX.1 [dev] NC — les SORTIES restent libres
    'cogvideox-license':      (NON_COMMERCIAL, True),  # CogVideoX — recherche libre ; commercial = enregistrement
    'hunyuan-community':      (INTERDITE, True),       # Tencent Hunyuan — « excluding … European Union »
    # ── Ajoutées le 2026-11-13 (registre des licences revu rétroactivement, demande de Fabien) ──
    'fair-noncommercial-research': (NON_COMMERCIAL, True),  # FAIR NC Research (Meta, PLM de perception_models)
    's-lab-1.0':              (NON_COMMERCIAL, True),  # S-Lab License 1.0 (NTU, CodeFormer) — non commerciale
    'nvidia-source-code':     (NON_COMMERCIAL, True),  # Nvidia Source Code License 1-Way Commercial (nvdiffrast) — recherche et évaluation (2026-12-30)
    'polyform-noncommercial': (NON_COMMERCIAL, True),  # PolyForm Noncommercial 1.0.0
    'lgpl':                   (COPYLEFT_FAIBLE, True), # LGPL sans version dite (même famille que 2.1 et 3.0)
    'mit-cmu':                (PERMISSIVE, True),      # MIT-CMU (SPDX)
    'psf-2.0':                (PERMISSIVE, True),      # Python Software Foundation License (« Python style »)
    # ── Licences des JEUX DE DONNÉES (2026-12-04), lues à leur adresse ────────────────────────
    'cc-by-nc-nd':            (NON_COMMERCIAL, True),  # WIDER FACE — version non dite par ses auteurs
    'r-uda-1.0':              (NON_COMMERCIAL, True),  # Research Use of Data Agreement v1.0 (Microsoft, DigiFace-1M)
    'non-commercial':         (NON_COMMERCIAL, True),  # usage non commercial écrit par les auteurs, sans nom de licence
    'research-only':          (NON_COMMERCIAL, True),  # usage de recherche écrit par les auteurs, sans nom de licence (2026-12-04)
    'public-domain':          (PERMISSIVE, False),     # domaine public déclaré, sans acte CC0
    'cdla-sharing-1.0':       (COPYLEFT_FAIBLE, True), # Community Data License Agreement – Sharing : les données rediffusées gardent la licence
    # Conditions d'usage d'un service distant : un texte maison, à lire service par service.
    SERVICE_TERMS:            (A_QUALIFIER, False),
}

#: Ce qu'un amont écrit quand il ne dit RIEN : une licence inconnue, pas un identifiant de plus.
_SILENT = {'unknown', 'none', 'n/a', 'na', 'other/unknown'}

#: Graphies rencontrées en amont → identifiant normalisé. PyPI rend du texte libre
#: (« Apache 2.0 License », « BSD 3-Clause License »), HuggingFace du SPDX minuscule : sans
#: ce recoupement la même licence comptait deux fois dans la synthèse.
_ALIAS = {
    'apache 2.0': 'apache-2.0', 'apache-2': 'apache-2.0', 'apache': 'apache-2.0',
    'apache software license': 'apache-2.0',
    'bsd 3-clause': 'bsd-3-clause', 'bsd-3': 'bsd-3-clause', 'bsd license': 'bsd',
    'mit license': 'mit', 'the mit license': 'mit',
    'gnu general public license v3': 'gpl-3.0',
    'gnu affero general public license v3': 'agpl-3.0', 'agpl': 'agpl-3.0', 'agpl-3': 'agpl-3.0',
    'cc0': 'cc0-1.0', 'cc-by-nc': 'cc-by-nc-4.0', 'cc-by': 'cc-by-4.0',
    'etalab': 'etalab-2.0', 'licence ouverte': 'etalab-2.0',
    'isc license': 'isc',
    # Graphies relevées dans les registres le 2026-11-13 (15 textes « à qualifier » qui étaient
    # des licences connues).
    'apache license 2.0': 'apache-2.0', 'apache license version 2.0': 'apache-2.0',
    'creative commons attribution-noncommercial 4.0 international': 'cc-by-nc-4.0',
    'cc by 4.0': 'cc-by-4.0', 'cc by-nc 4.0': 'cc-by-nc-4.0',
    'cc by-nc-sa 4.0': 'cc-by-nc-sa-4.0', 'cc by-nc-sa 3.0': 'cc-by-nc-sa-3.0',
    'cc by-nc-nd': 'cc-by-nc-nd', 'cc by-nc-nd 4.0': 'cc-by-nc-nd-4.0', 'public domain': 'public-domain',
    'gnu general public license v3 or later': 'gpl-3.0', 'gplv3+': 'gpl-3.0',
    'lgpl-2.1-or-later': 'lgpl-2.1', 'lgpl-2.1-only': 'lgpl-2.1',
    'lgpl-3.0-only': 'lgpl-3.0', 'lgpl-3.0-or-later': 'lgpl-3.0',
    'the unlicense': 'unlicense', 'sam license': 'sam-license', 'sam': 'sam-license',
    'fair noncommercial research': 'fair-noncommercial-research',
    's-lab license 1.0': 's-lab-1.0', 's-lab 1.0': 's-lab-1.0',
    'nvidia source code license': 'nvidia-source-code',
    'polyform noncommercial': 'polyform-noncommercial', 'python style': 'psf-2.0',
    # Graphies lues dans les métadonnées des dépendances installées (2026-11-15, `transitives`).
    'new bsd': 'bsd-3-clause', '3-clause bsd': 'bsd-3-clause', 'revised bsd': 'bsd-3-clause',
    'freebsd': 'bsd-2-clause', 'apache software license 2.0': 'apache-2.0',
    'psfl': 'psf-2.0', 'python software foundation': 'psf-2.0',
    'lgplv3': 'lgpl-3.0', 'gnu lesser general public license v3': 'lgpl-3.0',
    'gnu lesser general public license v3 or later': 'lgpl-3.0', 'lgpl-2.1+': 'lgpl-2.1',
    'gnu general public license v2 or later': 'gpl-2.0',
}


def normaliser_licence(brut) -> str:
    """
    Texte libre → identifiant canonique. `''` si rien d'exploitable.

    'AGPL-3.0 License (https://ultralytics.com/license)' → 'agpl-3.0'
    'Apache 2.0 License'                                 → 'apache-2.0'
    'BSD 3-Clause License'                               → 'bsd-3-clause'

    Consommé aussi par `model_manager.services.weights_metadata` : la normalisation appartient au
    domaine licence, pas au lecteur de poids qui n'en est qu'un producteur parmi d'autres.
    """
    if not brut:
        return ''
    texte = str(brut).strip().lower()
    if not texte:
        return ''
    # On coupe ce qui suit une parenthèse ou une virgule : les amonts collent souvent l'URL.
    texte = re.split(r'[(,]', texte, 1)[0].strip()
    texte = texte.rstrip('.').strip()
    if texte in _SILENT:
        return ''
    if texte in _CATALOGUE:
        return texte
    if texte in _ALIAS:
        return _ALIAS[texte]
    sans_suffixe = re.sub(r'\s+licen[cs]e$', '', texte).strip()
    if sans_suffixe in _CATALOGUE:
        return sans_suffixe
    if sans_suffixe in _ALIAS:
        return _ALIAS[sans_suffixe]
    # Premier jeton plausible (« agpl-3.0 license » sans espace normalisable).
    m = re.match(r'^([a-z0-9.+-]{2,})', sans_suffixe)
    if m and m.group(1) in _CATALOGUE:
        return m.group(1)
    return sans_suffixe[:64] or ''


#: Opérateur d'une expression SPDX — en MAJUSCULES, comme la spécification les écrit : un « and »
#: minuscule appartient au NOM d'une licence en texte libre (« Research and Commercial License »).
_SPDX_OPERATOR = re.compile(r'\s+(AND|OR)\s+')


def license_terms(expression) -> tuple[str, list]:
    """`(opérateur, [identifiants normalisés])` d'une expression SPDX à un niveau (2026-11-05).

    'apache-2.0 AND mit' → ('AND', ['apache-2.0', 'mit']) ; 'MIT OR Apache-2.0' → ('OR', […]) ;
    une licence seule → ('', [son identifiant]) ; rien → ('', []). Une expression qui mêle AND et
    OR, ou qui porte des parenthèses, n'est pas décomposée — on ne devine pas sa priorité.

    POURQUOI. Une licence composée est un fait : les poids de Whisper sont publiés par OpenAI
    (apache-2.0), leur conversion CTranslate2 par Systran (mit), et le modèle que WAMA installe
    porte les deux (`apache-2.0 AND mit`, décision de Fabien). Les librairies en portaient déjà
    (`MIT AND MPL-2.0`) : `normaliser_licence` les qualifiait par leur PREMIER jeton.
    """
    text = str(expression or '').strip()
    if not text:
        return '', []
    parts = _SPDX_OPERATOR.split(text)
    operators = set(parts[1::2])
    if len(operators) != 1 or '(' in text:
        ident = normaliser_licence(text)
        return '', [ident] if ident else []
    return operators.pop(), [normaliser_licence(p) for p in parts[0::2]]


def qualifier(licence: str) -> dict:
    """`{id, famille, rang, libelle, attribution}` — `rang` croît avec la contrainte.

    Une expression composée (`license_terms`) se qualifie par ses termes : `AND` oblige à TOUS,
    donc au plus contraignant ; `OR` laisse choisir, donc le moins contraignant. L'attribution
    est due dès qu'un terme l'exige."""
    operator, terms = license_terms(licence)
    if operator:
        parts = [qualifier(term) for term in terms]
        chosen = (max if operator == 'AND' else min)(parts, key=lambda q: q['rang'])
        return {**chosen, 'id': f' {operator} '.join(q['id'] or '?' for q in parts),
                'attribution': any(q['attribution'] for q in parts)}
    ident = normaliser_licence(licence)
    if not ident:
        rang, attribution = INCONNUE, True
        ident = ''
    else:
        rang, attribution = _CATALOGUE.get(ident, (A_QUALIFIER, True))
    libelle, explication = FAMILLES[rang]
    return {'id': ident, 'rang': rang, 'famille': libelle,
            'explication': explication, 'attribution': attribution}


# ── Inventaire des registres ──────────────────────────────────────────────────────────────

def service_terms(source_key) -> tuple:
    """`(texte de licence, adresse)` des conditions d'usage du service `source_key` — `('', None)`
    quand le service n'en déclare pas : des conditions non établies sont une licence inconnue."""
    from wama.common import external_sources
    source = external_sources.by_key().get(source_key)
    terms = source.terms_url if source else ''
    return (SERVICE_TERMS, terms) if terms else ('', None)


def served_under_terms(model) -> bool:
    """Un modèle SERVI par un service distant relève des conditions du service — même quand la
    licence de ses poids est connue (un modèle ouvert servi par un tiers) : WAMA n'en détient pas
    les poids, c'est l'usage du service qu'il doit tenir."""
    from wama.model_manager.models import EXECUTION_CLOUD
    return model.execution == EXECUTION_CLOUD


def model_licence(model) -> str:
    """Le texte de licence qui VAUT pour une ligne du catalogue : le sien ; sinon, pour un modèle
    servi, les conditions de son service. Une seule lecture, pour l'audit et la scène des modèles."""
    return service_terms(model.source)[0] if served_under_terms(model) else model.license


def _lignes_modeles():
    from wama.model_manager.models import AIModel
    for m in AIModel.objects.filter(is_proposed=False).order_by('model_key'):
        if served_under_terms(m):
            continue                                   # compté sous son service (`_service_lines`)
        yield {'registre': 'model', 'cle': m.model_key, 'nom': m.name,
               'licence': m.license, 'auteur': m.author,
               'url': m.platform_url, 'detail': m.get_model_type_display()}


def _lignes_librairies():
    from wama.common.models import Library
    for l in Library.objects.all().order_by('key'):
        yield {'registre': 'library', 'cle': l.key, 'nom': l.name or l.key,
               'licence': l.license, 'auteur': l.author,
               'url': l.repository or None, 'detail': l.version or ''}


def _service_lines():
    """UNE ligne par service distant qui sert des modèles du catalogue — pas une par modèle : ce
    sont les conditions du service qui s'appliquent, les mêmes pour tout ce qu'il sert.

    La licence des POIDS d'un modèle servi, quand elle est connue (un modèle ouvert servi par un
    tiers), se lit À TITRE D'INFORMATION sur la ligne du service (`weights`, et dans `detail`) :
    elle ne qualifie pas la ligne (décision de Fabien, 2026-11-16 : « voir les deux »)."""
    from collections import Counter

    from wama.common import external_sources
    from wama.model_manager.models import AIModel
    served, weights = Counter(), defaultdict(Counter)
    for m in AIModel.objects.filter(is_proposed=False).only('source', 'execution', 'license'):
        if served_under_terms(m):
            served[m.source] += 1
            if m.license:
                weights[m.source][qualifier(m.license)['id'] or m.license] += 1
    sources = external_sources.by_key()
    for key, n in sorted(served.items()):
        source = sources.get(key)
        text, url = service_terms(key)
        hosting = external_sources.CLOUD_ORIGIN_LABELS.get(source.hosting, '') if source else ''
        count = f"{n} modèle servi" if n == 1 else f"{n} modèles servis"
        known = weights[key].most_common()
        shown = ', '.join(f'{ident} ×{k}' for ident, k in known[:WEIGHTS_SHOWN])
        if len(known) > WEIGHTS_SHOWN:
            shown += f' (+{len(known) - WEIGHTS_SHOWN})'
        yield {'registre': 'service', 'cle': key, 'nom': source.label if source else key,
               'licence': text, 'auteur': '', 'url': url, 'weights': known,
               'detail': ' · '.join(x for x in (count, hosting, f'poids : {shown}' if shown else '') if x)}


def _lignes_medias(user=None):
    from wama.media_library.models import SystemAsset, UserAsset
    for a in SystemAsset.objects.filter(is_active=True).order_by('name'):
        yield {'registre': 'media', 'cle': f"system:{a.pk}", 'nom': a.name,
               'licence': a.license, 'auteur': a.author,
               'url': a.source_url or None, 'detail': a.get_asset_type_display()}
    qs = UserAsset.objects.all()
    if user is not None and user.is_authenticated:
        # Une page d'audit ne doit pas révéler les médias des autres : on s'en tient au
        # périmètre visible (privé de l'utilisateur + partages unité/public).
        try:
            from wama.common.models import scoped_visible_q
            qs = qs.filter(scoped_visible_q(user, owner_field='user'))
        except Exception:
            qs = qs.filter(user=user)
    for a in qs.order_by('name'):
        yield {'registre': 'media', 'cle': f"user:{a.pk}", 'nom': a.name,
               'licence': a.license, 'auteur': a.author,
               'url': a.source_url or None, 'detail': a.get_asset_type_display()}


def _dataset_lines():
    """Un jeu par ligne, sous la licence qui VAUT pour lui : celle qu'il porte, et pour un jeu dérivé
    la plus contraignante de ses sources (`datasets.license_expression`)."""
    from wama.common.services import datasets
    corpus = datasets.manifests()
    for key, manifest in sorted(corpus.items()):
        source = (manifest.get('body') or {}).get('source') or {}
        yield {'registre': 'dataset', 'cle': key, 'nom': manifest.get('name') or key,
               'licence': datasets.license_expression(key, corpus),
               'auteur': datasets.authors(key, corpus), 'url': source.get('license_url') or source.get('origin'),
               'detail': source.get('version') or ''}


def inventaire(user=None) -> list:
    """Toutes les lignes des registres, chacune qualifiée. Aucune écriture."""
    lignes = []
    for source in (_lignes_modeles(), _service_lines(), _lignes_librairies(), _dataset_lines(),
                   _lignes_medias(user)):
        for ligne in source:
            ligne['q'] = qualifier(ligne['licence'])
            lignes.append(ligne)
    return lignes


# ── Dépendances TRANSITIVES : lues, jamais inscrites ───────────────────────────────────────

def transitives(installed=None, registry_keys=None) -> dict:
    """Les distributions installées que le registre ne porte PAS — les dépendances des librairies
    du registre —, lues dans les métadonnées de l'environnement (`library_index.
    installed_distributions`) : une source DÉRIVÉE de plus, pas 500 lignes de registre (décision
    de Fabien, 2026-11-15). Seules les EXCEPTIONS sont listées — tout ce qui n'est ni permissif ni
    copyleft faible —, chacune avec les librairies du registre qui la tirent ; le reste est compté
    par famille. Vaut pour l'environnement de CE processus."""
    from wama.common.services import library_index
    if installed is None:
        installed = library_index.installed_distributions()
    if registry_keys is None:
        from wama.common.models import Library
        registry_keys = list(Library.objects.values_list('key', flat=True))
    parents = library_index.pulled_by(installed, registry_keys)
    families, exceptions = defaultdict(int), []
    outside = library_index.unregistered(installed, registry_keys)
    for name, dist in sorted(outside.items()):
        q = qualifier(dist['license'])
        families[q['famille']] += 1
        if q['rang'] > COPYLEFT_FAIBLE:
            exceptions.append({'nom': dist['name'], 'version': dist['version'],
                               'licence': dist['license'], 'q': q,
                               'pulled_by': parents.get(name, [])})
    exceptions.sort(key=lambda e: (-e['q']['rang'], e['nom'].lower()))
    return {'total': len(outside), 'families': dict(families), 'exceptions': exceptions,
            'unpulled': sum(1 for name in outside if name not in parents)}


# ── Traversée par app (composition déclarée par les manifestes) ────────────────────────────

def _requires_par_app() -> dict:
    """`{app_id: [(kind, key), …]}` lu dans le corpus de manifestes d'app."""
    from wama.common.manifests.corpus import corpus_manifests

    resultat = {}
    for fichier, manifeste in corpus_manifests('app'):
        besoins = [(r.get('kind'), r.get('key'))
                   for r in (manifeste.get('requires') or [])
                   if isinstance(r, dict) and r.get('kind') and r.get('key')]
        resultat[manifeste.get('key') or fichier.stem] = besoins
    return resultat


def par_app(lignes=None) -> list:
    """
    Pour chaque app : les licences TRAVERSÉES par ce qu'elle requiert, et la plus contraignante.

    C'est la question qui compte au moment de publier un résultat — et elle se CALCULE depuis la
    composition déjà déclarée (`requires`), elle ne se saisit pas. C'est ce qui empêche cette vue
    de devenir un registre de plus.
    """
    lignes = lignes if lignes is not None else inventaire()
    index = {(l['registre'], l['cle']): l for l in lignes}
    apps = []
    for app_id, besoins in sorted(_requires_par_app().items()):
        traversees, manquants = {}, 0
        for kind, key in besoins:
            ligne = index.get((kind, key))
            if ligne is None:
                manquants += 1
                continue
            q = ligne['q']
            cle_licence = q['id'] or '(inconnue)'
            entree = traversees.setdefault(
                cle_licence, {'id': cle_licence, 'q': q, 'n': 0, 'exemples': []})
            entree['n'] += 1
            if len(entree['exemples']) < 3:
                entree['exemples'].append(ligne['nom'])
        pire = max((e['q'] for e in traversees.values()), key=lambda q: q['rang'], default=None)
        apps.append({
            'app': app_id,
            'licences': sorted(traversees.values(), key=lambda e: (-e['q']['rang'], e['id'])),
            'pire': pire,
            'requires': len(besoins),
            'hors_registre': manquants,
        })
    return apps


#: Clé stable d'une famille, à côté de son rang : ce par quoi un gabarit ou un rapport la nomme
#: (`briefing()['family']['non_commercial']`) sans écrire un numéro de rang.
FAMILY_KEYS = {PERMISSIVE: 'permissive', COPYLEFT_FAIBLE: 'weak_copyleft',
               COPYLEFT_FORT: 'strong_copyleft', NON_COMMERCIAL: 'non_commercial',
               A_QUALIFIER: 'to_qualify', INCONNUE: 'unknown', INTERDITE: 'forbidden'}


def briefing(lines=None, crossed=None) -> dict:
    """Les MESURES que citent la présentation « Licences et dépôt » (`wama.views.licensing`) et
    son rapport (`scripts/reports/build_licensing_report.py`) — une lecture, pour que les deux
    disent les mêmes chiffres (2026-11-25).

    `families` : TOUTES les familles dans l'ordre des rangs, vides comprises (`family` : les
    mêmes par clé) ; `agpl` : ce que WAMA lie sous AGPL-3.0 — la raison de sa propre licence ;
    `forbidden` : les modèles et librairies sans aucun droit sur notre territoire ; `apps` : la
    famille la plus contraignante que chaque app traverse (`crossed` : la traversée `par_app`
    déjà faite par l'appelant). Aucun média n'est NOMMÉ : la lecture compte ceux de tous les
    comptes (`inventaire()` sans utilisateur) et n'en montre aucun. Les comptes de la page des
    licences (`synthese()['stats']`) se lisent ici aussi : un compte ne se calcule qu'une fois."""
    from wama.common.app_registry import app_identity

    lines = lines if lines is not None else inventaire()
    families = [{'key': FAMILY_KEYS[rank], 'rank': rank, 'label': label, 'explanation': explanation,
                 'count': 0, 'registries': dict.fromkeys(REGISTRES, 0)}
                for rank, (label, explanation) in FAMILLES.items()]
    agpl = {'models': 0, 'libraries': []}
    forbidden = []
    for line in lines:
        family = families[line['q']['rang']]
        family['count'] += 1
        family['registries'][line['registre']] += 1
        # « AGPL-3.0 OR MIT » se prend sous MIT : seule compte la ligne que l'AGPL QUALIFIE.
        if line['q']['rang'] == COPYLEFT_FORT and 'agpl-3.0' in license_terms(line['licence'])[1]:
            if line['registre'] == 'model':
                agpl['models'] += 1
            elif line['registre'] == 'library':
                agpl['libraries'].append(line['nom'])
        if line['q']['rang'] == INTERDITE and line['registre'] != 'media':
            forbidden.append(line['nom'])
    known = sum(1 for line in lines if line['q']['id'])
    apps = [{'key': a['app'], 'label': app_identity(a['app'])['label'], 'requires': a['requires'],
             'worst_key': FAMILY_KEYS[a['pire']['rang']] if a['pire'] else '',
             'worst_label': a['pire']['famille'] if a['pire'] else ''}
            for a in (crossed if crossed is not None else par_app(lines))]
    return {'total': len(lines), 'known': known, 'unknown': len(lines) - known,
            'families': families, 'family': {f['key']: f for f in families},
            'agpl': agpl, 'forbidden': forbidden, 'apps': apps}


def synthese(user=None) -> dict:
    """Photo complète : lignes, répartition, plus contraignante, et ce qu'il faut citer."""
    lignes = inventaire(user)

    par_licence = defaultdict(lambda: {'n': 0, 'q': None, 'registres': defaultdict(int)})
    for l in lignes:
        cle = l['q']['id'] or '(inconnue)'
        par_licence[cle]['n'] += 1
        par_licence[cle]['q'] = l['q']
        par_licence[cle]['registres'][l['registre']] += 1
    repartition = sorted(
        ({'id': k, **v, 'registres': dict(v['registres'])} for k, v in par_licence.items()),
        key=lambda e: (-e['q']['rang'], -e['n']),
    )

    connues = [l for l in lignes if l['q']['id']]
    # « Embarquée » : un jeu de données n'est pas dans WAMA, WAMA le désigne sur le partage.
    pire = max((l['q'] for l in connues if l['registre'] != 'dataset'),
               key=lambda q: q['rang'], default=None)

    # À citer = licence à attribution ET auteur connu. Le cas « attribution exigée mais auteur
    # inconnu » est compté à part : c'est une dette juridique, pas un détail d'affichage.
    a_citer = [l for l in lignes if l['q']['attribution'] and l['q']['id'] and l['auteur']]
    attribution_sans_auteur = [l for l in lignes
                               if l['q']['attribution'] and l['q']['id'] and not l['auteur']]

    apps = par_app(lignes)
    counts = briefing(lignes, apps)
    return {
        'lignes': lignes,
        'repartition': repartition,
        'pire': pire,
        'apps': apps,
        'stats': {
            'total': counts['total'],
            'connues': counts['known'],
            'inconnues': counts['unknown'],
            'non_commercial': counts['family']['non_commercial']['count'],
            'a_qualifier': counts['family']['to_qualify']['count'],
            'a_citer': len(a_citer),
            'attribution_sans_auteur': len(attribution_sans_auteur),
        },
        'attribution_sans_auteur': attribution_sans_auteur,
        'transitives': transitives(),
    }
