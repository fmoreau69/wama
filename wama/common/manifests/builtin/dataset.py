"""
Kind `dataset` — généralisation d'un manifeste de toolbox tierce (référence quasi-idéale).

À la différence de `app`/`model` (EXTRAITS du code existant), un `dataset` est AUTORÉ : le manifeste EST
l'origine (wama-dev-ai explore un dossier projet → infère un brouillon → l'humain valide). Donc PAS de
`extract` : ce kind est validate + store.

⚠ Et PAS de `write_back` non plus — mais pas pour la même raison que les autres kinds, d'où cette
mise au point (Fabien, 2026-08-05 ; la formulation précédente parlait de « projection » et de
« instancier le dataset », ce qui induisait en erreur).

Un dataset ne s'INSTANCIE pas : c'est un **accès**. Les données sont un corpus d'expérimentation
qui vit dans une arborescence sur un serveur, et `source.ref` en donne le chemin. Il n'y a aucune
table de registre où écrire — `dataset` est d'ailleurs le SEUL kind sans contrepartie
(app→apps, model→AIModel, library→Library, project→Project, dataset→∅). Le manifeste EST la
représentation du dataset ; l'exploitation se fait depuis **wama-data**.

Le chantier ultérieur n'est donc pas une projection mais un **reader source-agnostique** : le code
qui va lire `source.ref` et rendre les `signals`/`records` déclarés ici. Ne pas le confondre avec
`write_back`, qui pour les autres kinds signifie « écrire dans le registre ».

Généralisation du modèle tiers → WAMA (cf. mémoire project_manifests_projects) :
  - `das`/`channel`/`signal` typés + unités        → `signals[]` typés sur `data_types` (source-agnostique)
  - `reference_table` (enums : NV_AnnotationTag…)   → `reference_tables{}`
  - `record`/`timeseries` (GNSS→geo_track, …)       → `records[]` (groupements de signaux)
  - couche propriété/projet/visibilité (absente du modèle tiers) → portée par l'ENVELOPPE commune (world/visibility/scope)
"""

from __future__ import annotations

from ..kinds import ManifestKind, register_kind

# Sources brutes reconnues (le reader WAMA sera source-AGNOSTIQUE — pas que rtMapsOutputName).
# `share` (2026-12-04) : un dossier du partage des jeux du labo ; `source.ref` est alors RELATIF à sa
# racine (`mirror_sync.resolve_remote_root('DATASETS')`), jamais un chemin de machine.
DATASET_SOURCES = ('rtmaps', 'lsl', 'rosbag', 'csv', 'parquet', 'db', 'docs', 'share', 'other')

# ── LA FICHE D'UN JEU (2026-12-04, `WAMA_APPRENTISSAGE §8quater`) ──────────────────────────────
# Ce que le registre des jeux (`common/services/datasets.py`) et la page des licences LISENT. Les
# champs sont facultatifs, sauf la licence ; leurs valeurs sont des vocabulaires FERMÉS avec leur
# libellé, pour que la page filtre sur des mots connus. Une valeur neuve s'ajoute ici, avec le
# premier jeu qui la porte. Trois vocabulaires existaient déjà et sont CITÉS, pas recopiés : les
# tâches (`model_manager.models.ModelTask`), les formats d'annotation (`utils/dataset_formats`) et
# les types de données (`catalog/data_types`).

#: Les dossiers du partage où un jeu peut vivre (`WAMA_APPRENTISSAGE §8ter`, « Arborescence cible »).
SHARE_AREAS = {'sources': 'Tel que publié', 'derived': 'Dérivé',
               'archives': 'Archive non extraite'}

#: À quoi SERT un découpage. Ce n'est pas un fait du jeu entier : WIDER FACE sert à entraîner ET à
#: évaluer, par deux de ses découpages. La facette « Usage » de la page se dérive d'ici.
SPLIT_ROLES = {'train': 'Entraînement', 'validation': 'Validation', 'test': 'Évaluation',
               'sample': 'Échantillon', 'whole': 'Publié sans découpage',
               'experiment': 'Expérimentation'}

#: Ce que le jeu MONTRE ou fait entendre — sa catégorie, un champ et jamais un dossier.
SUBJECTS = {'face': 'Visages', 'expression': 'Expressions et émotions',
            'license plate': "Plaques d'immatriculation", 'vehicle': 'Véhicules',
            'road': 'Scènes de conduite', 'scene': 'Intérieurs et extérieurs',
            'everyday': 'Objets courants', 'violence': 'Scènes de violence',
            'speech': 'Parole', 'driving': 'Conduite en simulateur',
            'document': 'Documents', 'text': 'Textes'}

#: Ce que MESURE un flux (`signals[].nature`, décision de Fabien du 2026-12-25, `WAMA_DATA_WORLD
#: §11.8bis` point 2) : sa grandeur, là où `data_type` dit sa forme. Une PERSONNE la déclare — aucun
#: compte ne l'établit et un nom n'est pas une nature (§13.6). Une valeur vaut pour tout le flux ; un flux
#: qui en porte plusieurs les donne par colonne : `{"ecg": "cardiac", "eda": "electrodermal"}` (mesuré :
#: une même centrale d'acquisition range les deux dans une seule table).
SIGNAL_NATURES = {'cardiac': 'Activité cardiaque', 'electrodermal': 'Activité électrodermale',
                  'gaze': 'Regard', 'vehicle': 'Dynamique du véhicule'}

#: Le jeu porte-t-il des données personnelles ? Absent = pas encore regardé. Ne dit RIEN de la base
#: légale ni de l'information des personnes : celui qui DIFFUSE un jeu public répond de sa diffusion, le labo
#: de ses propres corpus et de ce qu'il FAIT d'un jeu public (`WAMA_APPRENTISSAGE §8quater`).
PERSONAL_DATA = {'none': 'Aucune', 'possible': 'Possibles, non vérifiées',
                 'identifiable': 'Personnes identifiables'}

#: L'USAGE qu'un jeu représente (2026-12-19, `WAMA_QUALITE §10.13` décision 2) : des CONTRAINTES
#: générales, jamais un nom d'usage — podcast, réunion, conférence, entretien, téléphone sont des
#: combinaisons de ces contraintes. Vocabulaire FERMÉ par contrainte ; `body.usage` en donne une
#: valeur, ou une liste quand le jeu en couvre plusieurs (un facteur de dégradation). Une contrainte
#: neuve s'ajoute ici avec le premier jeu qui la porte. Une note se lit par l'usage de son jeu
#: (`common/catalog/measures.dataset_of_reference`) : la dominance d'un modèle se juge usage par usage.
USAGE_CONSTRAINTS = {
    'sound': {'close_talk': 'Micro proche', 'room': 'Salle, micro distant',
              'field': 'Terrain (domicile, café, rue)', 'phone': 'Téléphone',
              'degraded': 'Dégradé (bruit, réverbération, compression)'},
    'speakers': {'one': 'Une voix', 'few': '2 à 4 voix', 'many': 'Plus de 4 voix'},
    'overlap': {'none': 'Sans chevauchement', 'some': 'Chevauchements'},
    # Le TYPE de la référence, donc de la métrique : mot à mot, hésitations comprises, ou le sens.
    'fidelity': {'verbatim': 'Verbatim (mot à mot)', 'coherence': 'Cohérence (le sens)'},
}

#: Les USAGES qu'une card peut déclarer (2026-12-19, `WAMA_QUALITE §10.13` M5 marche 2) — chacun une
#: COMBINAISON des contraintes ci-dessus, jamais un vocabulaire de plus : un jeu sert un usage quand,
#: pour chaque contrainte que l'usage pose, il déclare au moins une des valeurs admises
#: (`common/catalog/measures.usage_datasets`). Le tirage « auto » d'une card classe sur la mesure de
#: son usage quand WAMA en a une, sinon sur toute sa mesure (`model_selector._internal_values`). La
#: FIDÉLITÉ n'entre pas dans ses contraintes : c'est le type de la référence, donc de la métrique, pas
#: une situation d'enregistrement. Un usage dit en revanche, à part, celle qu'on en ATTEND par défaut
#: (`fidelity`, 2026-12-28, décision de Fabien : « verbatim pour un entretien, mais cohérence pour tout
#: le reste ») — ce qui choisit la lecture d'un résultat, jamais le modèle.
USAGE_PROFILES = {
    'meeting': {'label': 'Réunion', 'constraints': {'speakers': ['few', 'many'],
                                                    'overlap': ['some']}},
    'interview': {'label': 'Entretien', 'constraints': {'speakers': ['few'],
                                                        'sound': ['field', 'close_talk', 'room']},
                  'fidelity': 'verbatim'},
    'lecture': {'label': 'Conférence, cours', 'constraints': {'speakers': ['one'],
                                                              'sound': ['room', 'close_talk']}},
    'podcast': {'label': 'Podcast', 'constraints': {'speakers': ['one', 'few'],
                                                    'sound': ['close_talk']}},
    'phone': {'label': 'Téléphone', 'constraints': {'sound': ['phone']}},
}


def usage_choices():
    """Les choix du champ d'usage d'une card : « Auto » (aucun usage, la mesure entière), puis les
    usages déclarés ci-dessus — un callable, comme `pyannote_diarizer.pipeline_choices` : le modèle
    ne les recopie pas, et un usage neuf n'appelle pas de migration."""
    return [('auto', 'Auto')] + [(key, profile['label']) for key, profile in USAGE_PROFILES.items()]


#: Les deux fidélités (`USAGE_CONSTRAINTS['fidelity']`) : STRICTE, tout écart compte ; TOLÉRANTE, un
#: écart qui ne change pas le sens ne compte pas.
VERBATIM, COHERENCE = 'verbatim', 'coherence'


def fidelity_choices():
    """Les choix du champ de fidélité d'une card : « Selon l'usage », puis les fidélités déclarées."""
    return [('auto', "Selon l'usage")] + list(USAGE_CONSTRAINTS['fidelity'].items())


def usage_fidelity(usage) -> str:
    """La fidélité qu'un usage attend par défaut : celle qu'il déclare, sinon la cohérence — « Auto »
    compris (décision de Fabien, 2026-12-28)."""
    return (USAGE_PROFILES.get(str(usage or '')) or {}).get('fidelity') or COHERENCE


def fidelity_of(item) -> str:
    """La fidélité demandée à CETTE card : son réglage `fidelity`, sinon celle de son `usage`. Une card
    qui n'a pas ce réglage se lit au plus strict, comme avant lui."""
    if not hasattr(item, 'fidelity'):
        return VERBATIM
    asked = str(item.fidelity or '')
    return asked if asked in USAGE_CONSTRAINTS['fidelity'] else usage_fidelity(getattr(item, 'usage', ''))


#: L'état de la source PUBLIQUE, pas de notre copie. `withdrawn` : retirée par ses auteurs — elle
#: survit par ses copies et ses dérivés, et ne se cite plus comme un jeu disponible.
SOURCE_STATES = {'published': 'Publiée', 'withdrawn': 'Retirée par ses auteurs',
                 'unknown': 'Adresse non retrouvée'}

#: Ce qui FONDE un lien de dérivation : `files` = même nom ET même taille, fichier par fichier.
EVIDENCE = {'recipe': 'recette du partage', 'files': 'mêmes fichiers',
            'names': "mêmes noms d'images", 'statement': 'dit par la fiche du jeu'}

#: La licence d'un jeu que le labo a FABRIQUÉ à partir d'autres : il n'en a pas à lui, celle qui vaut est la
#: plus contraignante de ses sources (`services/datasets.license_expression`). Se DÉCLARE : vide veut dire
#: « cherchée, non établie », et ne se lit jamais comme un héritage.
INHERITED_LICENSE = 'inherited'

#: Rôles d'un axe du PLAN D'EXPÉRIENCE (`WAMA_DATA_WORLD §13.3`). Vocabulaire **FERMÉ** ; les clés
#: et libellés, eux, sont **ouverts** — c'est ce qui rend la taxonomie universelle (une passation de
#: conduite, une série d'essais mécaniques et une campagne de comptage se décrivent avec les mêmes
#: trois rôles, seuls les libellés changent).
#:
#: Le critère vient de SDMX (ISO 17369, §13.3ter) et il ne parle **ni de mesure ni d'unité** :
#:   • `factor`      — IDENTIFIE une observation (retire-le : deux observations deviennent
#:                     indiscernables). C'est la *dimension* SDMX ;
#:   • `attribute`   — QUALIFIE une observation sans l'identifier. C'est l'*attribute* SDMX ;
#:   • `observation` — le GRAIN : le facteur le plus fin, celui qui porte l'indépendance
#:                     statistique. DDI l'appelle « unité d'analyse ».
#:
#: ⚠ `block` et `covariate` ont été délibérément ÉCARTÉS : ils nomment un rôle **dans un modèle
#: donné** (« sans intérêt », « inclus pour contrôler »), pas un fait de corpus. Le manifeste
#: déclare ce que le corpus EST, jamais ce qu'une analyse en fera.
AXIS_ROLES = ('observation', 'factor', 'attribute')

#: Clés d'axe réservées aux facteurs (y compris ceux de rôle `observation`, qui SONT des facteurs).
_FACTOR_ONLY = ('contains', 'crosses', 'levels', 'manipulated', 'counterbalanced')


def _valid_data_types() -> set:
    # Accesseur PUBLIC depuis le 2026-09-16 : cette compréhension vivait ici et dans 4 autres
    # modules (studio ×3, garde de la médiathèque, test du catalogue de fonctions).
    from wama.common.catalog.data_types import known_types
    return known_types()


def _validate_axes(axes, reference_tables: dict, errs: list) -> None:
    """Valide le PLAN D'EXPÉRIENCE (`WAMA_DATA_WORLD §13`). Écrit dans `errs`, ne rend rien.

    Ce qui est vérifié ici est **structurel** et mécanique — jamais un jugement d'analyse :
    l'existence des renvois, l'exclusivité des clés par rôle, et l'ABSENCE DE CYCLE dans la
    nidification (`contains` est récursif — une situation de suivi peut porter des
    sous-situations —, mais une boucle rendrait le plan insensé).
    """
    if not isinstance(axes, list):
        errs.append("axes doit être une liste de {key, role, ...}")
        return

    cles: dict = {}
    for i, a in enumerate(axes):
        if not isinstance(a, dict):
            errs.append(f"axes[{i}] doit être un dict"); continue
        k = a.get('key')
        if not k or not isinstance(k, str):
            errs.append(f"axes[{i}] : 'key' manquant ou non-str"); continue
        if k in cles:
            errs.append(f"axes : key '{k}' dupliquée")
        cles[k] = a

    grains = [k for k, a in cles.items() if a.get('role') == 'observation']

    for k, a in cles.items():
        role = a.get('role')
        if role not in AXIS_ROLES:
            errs.append(f"axes['{k}'] : role '{role}' invalide (attendu: {', '.join(AXIS_ROLES)})")
            continue

        # ── exclusivité des clés par rôle ────────────────────────────────────
        # `observation` EST un facteur (le plus fin) : il garde donc les clés de facteur.
        if role == 'attribute':
            for interdit in _FACTOR_ONLY:
                if interdit in a:
                    errs.append(f"axes['{k}'] : '{interdit}' n'a de sens que sur un facteur, "
                                f"pas sur un attribute")
        elif 'attached_to' in a:
            errs.append(f"axes['{k}'] : 'attached_to' n'a de sens que sur un attribute "
                        f"(un facteur se relie par contains/crosses)")

        # ── renvois : tout ce qui cite un axe doit citer un axe QUI EXISTE ───
        for champ in ('contains', 'crosses', 'attached_to'):
            cible = a.get(champ)
            if cible is None:
                continue
            if not isinstance(cible, str):
                errs.append(f"axes['{k}'].{champ} doit être la clé d'un autre axe")
            elif cible == k:
                errs.append(f"axes['{k}'].{champ} se réfère à lui-même")
            elif cible not in cles:
                errs.append(f"axes['{k}'].{champ} : axe inconnu '{cible}'")

        if a.get('contains') and a.get('contains') == a.get('crosses'):
            errs.append(f"axes['{k}'] : contains et crosses désignent le même axe "
                        f"('{a.get('contains')}') — niché OU croisé, jamais les deux")

        # ── derived_from : un autre axe, ou un manifeste (typiquement un `model`) ──
        # Le second cas est le PROFIL APPRIS : un facteur dont les niveaux ne viennent pas du
        # protocole mais d'un modèle (`WAMA_APPRENTISSAGE.md`). La provenance reste déclarée.
        df = a.get('derived_from')
        if df is not None:
            if isinstance(df, str):
                if df not in cles:
                    errs.append(f"axes['{k}'].derived_from : axe inconnu '{df}'")
            elif isinstance(df, dict):
                if not (df.get('kind') and df.get('key')):
                    errs.append(f"axes['{k}'].derived_from : référence de manifeste malformée "
                                f"(attendu {{kind, key}})")
            else:
                errs.append(f"axes['{k}'].derived_from doit être une clé d'axe ou {{kind, key}}")

        # ── niveaux : 'ref:<table>' renvoie au catalogue déjà existant ───────
        lv = a.get('levels')
        if isinstance(lv, str):
            if not lv.startswith('ref:'):
                errs.append(f"axes['{k}'].levels : chaîne attendue sous la forme 'ref:<table>'")
            elif lv[4:] not in (reference_tables or {}):
                errs.append(f"axes['{k}'].levels : reference_tables['{lv[4:]}'] absente")
        elif lv is not None and not isinstance(lv, list):
            errs.append(f"axes['{k}'].levels doit être une liste ou 'ref:<table>'")

        for drapeau in ('manipulated', 'counterbalanced'):
            if drapeau in a and not isinstance(a[drapeau], bool):
                errs.append(f"axes['{k}'].{drapeau} doit être un booléen")

    # ── PLUSIEURS UNITÉS D'OBSERVATION : autorisé, mais alors plus rien d'implicite ──
    # Un corpus peut porter deux grains non emboîtés (dyade conducteur+passager, plusieurs
    # sujets codés dans une même observation). Tant qu'il n'y en a qu'un, le rattachement peut
    # rester sous-entendu ; dès qu'il y en a deux, « à quoi se rapporte cet axe ? » n'a plus de
    # réponse par défaut — et un défaut deviné est le genre d'erreur qu'on découvre à l'analyse.
    if len(grains) > 1:
        for k, a in cles.items():
            if a.get('role') == 'observation':
                continue
            if not (a.get('contains') or a.get('crosses') or a.get('attached_to')):
                errs.append(f"axes['{k}'] : {len(grains)} unités d'observation déclarées "
                            f"({', '.join(sorted(grains))}) — le rattachement "
                            f"(contains/crosses/attached_to) devient obligatoire")
    elif not grains and cles:
        errs.append("axes : aucune unité d'observation (role='observation') — le grain du corpus "
                    "n'est pas déclaré")

    # ── cycles de nidification ───────────────────────────────────────────────
    for depart in cles:
        vu, courant = set(), depart
        while courant is not None:
            if courant in vu:
                errs.append(f"axes : cycle de nidification via contains, passant par '{depart}'")
                break
            vu.add(courant)
            suivant = cles.get(courant, {}).get('contains')
            courant = suivant if isinstance(suivant, str) and suivant in cles else None


def _known_tasks() -> set:
    from wama.model_manager.models import ModelTask
    return set(ModelTask.values)


def _known_formats() -> set:
    """Les formats d'annotation qu'un lecteur de WAMA sait ouvrir, plus ceux qu'un jeu porte sans
    lecteur : `voc` (Pascal VOC, deux jeux de plaques) entre à `READERS` avec le premier banc."""
    from wama.common.utils.dataset_formats import (
        DEPTH_READERS, OCR_READERS, READERS, TRANSLATION_READERS,
    )
    return (set(READERS) | set(DEPTH_READERS) | set(OCR_READERS) | set(TRANSLATION_READERS)
            | {'voc'})


def _relative_to_share(path) -> bool:
    """Un chemin RELATIF à la racine du partage, sans remontée ni lecteur Windows."""
    text = str(path or '')
    return bool(text) and not text.startswith(('/', '\\')) and ':' not in text \
        and '..' not in text.replace('\\', '/').split('/')


def _validate_source_card(src: dict, errs: list, *, derived: bool) -> None:
    """Ce que `source` dit de la provenance : licence (obligatoire), emplacement, découpages."""
    # LICENCE — obligatoire, et « je ne sais pas » est une réponse ÉCRITE (`''`) qui dit ce qui a été
    # cherché. Un champ absent se lirait comme un oubli ; la page des licences classe `''` « Inconnue »,
    # la famille qui ne permet rien (`license_audit`).
    if 'license' not in src:
        errs.append("source.license manquant ('' = non établie, avec `license_origin` qui dit ce "
                    "qui a été cherché)")
    elif not isinstance(src['license'], str):
        errs.append("source.license doit être une chaîne")
    elif not src['license'] and not src.get('license_origin'):
        errs.append("source.license vide sans `license_origin` : dire ce qui a été cherché")
    elif src['license'] == INHERITED_LICENSE and not derived:
        errs.append(f"source.license '{INHERITED_LICENSE}' : un jeu sans `derived_from` n'hérite de personne")
    if src.get('type') == 'share':
        ref = src.get('ref')
        if ref and (not _relative_to_share(ref) or str(ref).split('/')[0] not in SHARE_AREAS):
            errs.append(f"source.ref '{ref}' : un jeu du partage se désigne relativement à sa racine, "
                        f"sous {', '.join(SHARE_AREAS)}")
    if src.get('archive') and src.get('type') == 'share' and not _relative_to_share(src['archive']):
        errs.append("source.archive : chemin relatif à la racine du partage attendu")
    if src.get('state') and src['state'] not in SOURCE_STATES:
        errs.append(f"source.state '{src['state']}' inconnu (attendu: {', '.join(SOURCE_STATES)})")
    splits = src.get('splits')
    if splits is None:
        return
    if not isinstance(splits, dict):
        errs.append("source.splits doit être un dict {nom: {role, count, description}}")
        return
    for name, split in splits.items():
        if not isinstance(split, dict):
            errs.append(f"source.splits['{name}'] doit être un dict {{role, count, description}}")
            continue
        if split.get('role') not in SPLIT_ROLES:
            errs.append(f"source.splits['{name}'] : role '{split.get('role')}' inconnu "
                        f"(attendu: {', '.join(SPLIT_ROLES)})")
        if 'count' in split and (not isinstance(split['count'], int) or split['count'] < 0):
            errs.append(f"source.splits['{name}'].count doit être un entier")


def _validate_card(body: dict, errs: list) -> None:
    """Les champs qui servent à CHOISIR un jeu et à en connaître les limites. Aucun n'est obligatoire :
    un corpus d'expérimentation n'a ni tâche, ni classes."""
    for field, known in (('tasks', _known_tasks), ('subjects', lambda: set(SUBJECTS))):
        values = body.get(field)
        if values is None:
            continue
        if not isinstance(values, list):
            errs.append(f"{field} doit être une liste"); continue
        vocabulary = known()
        for value in values:
            if value not in vocabulary:
                errs.append(f"{field} : '{value}' inconnu (attendu: {', '.join(sorted(vocabulary))})")

    annotations = body.get('annotations')
    if annotations is not None:
        if not isinstance(annotations, dict):
            errs.append("annotations doit être un dict {format, classes}")
        else:
            if annotations.get('format') not in _known_formats():
                errs.append(f"annotations.format '{annotations.get('format')}' inconnu "
                            f"(attendu: {', '.join(sorted(_known_formats()))})")
            if not isinstance(annotations.get('classes', []), list):
                errs.append("annotations.classes doit être une liste")

    if body.get('personal_data') is not None and body['personal_data'] not in PERSONAL_DATA:
        errs.append(f"personal_data '{body['personal_data']}' inconnu "
                    f"(attendu: {', '.join(PERSONAL_DATA)})")

    usage = body.get('usage')
    if usage is not None:
        if not isinstance(usage, dict):
            errs.append("usage doit être un dict {contrainte: valeur ou liste de valeurs}")
        else:
            for constraint, value in usage.items():
                known = USAGE_CONSTRAINTS.get(constraint)
                if known is None:
                    errs.append(f"usage : contrainte '{constraint}' inconnue "
                                f"(attendu: {', '.join(USAGE_CONSTRAINTS)})")
                    continue
                for v in (value if isinstance(value, list) else [value]):
                    if v not in known:
                        errs.append(f"usage.{constraint} : '{v}' inconnu "
                                    f"(attendu: {', '.join(known)})")

    # DÉRIVATION — la forme seule. Qu'un jeu cité EXISTE se vérifie contre le corpus
    # (`services/datasets.py`), pas ici : `validate` ne lit que le manifeste.
    for i, link in enumerate(_as_list(body, 'derived_from', errs)):
        if not isinstance(link, dict) or not link.get('dataset'):
            errs.append(f"derived_from[{i}] : {{dataset, evidence}} attendu")
        elif link.get('evidence') not in EVIDENCE:
            errs.append(f"derived_from['{link['dataset']}'] : evidence '{link.get('evidence')}' "
                        f"inconnue (attendu: {', '.join(EVIDENCE)})")
    for i, link in enumerate(_as_list(body, 'trained_models', errs)):
        if not isinstance(link, dict) or not link.get('model') or not link.get('evidence'):
            errs.append(f"trained_models[{i}] : {{model, evidence}} attendu — ce qui prouve que le "
                        f"modèle a vu ce jeu")
    for i, link in enumerate(_as_list(body, 'overlaps', errs)):
        if not isinstance(link, dict) or not link.get('dataset') or not isinstance(link.get('photos'), int) \
                or not isinstance(link.get('parts'), dict):
            errs.append(f"overlaps[{i}] : {{dataset, photos, parts}} attendu — les photos de ce jeu qu'on "
                        f"retrouve dans l'autre, et par découpage de l'autre, telles que les rend "
                        f"`check_datasets --common-images`")
    for field in ('benchmarks', 'issues', 'cited_as'):
        for i, text in enumerate(_as_list(body, field, errs)):
            if not isinstance(text, str) or not text.strip():
                errs.append(f"{field}[{i}] doit être un texte")


def _as_list(body: dict, field: str, errs: list) -> list:
    value = body.get(field)
    if value is None:
        return []
    if not isinstance(value, list):
        errs.append(f"{field} doit être une liste")
        return []
    return value


def signal_natures(signal: dict) -> list:
    """`[(colonne, nature)]` d'un flux déclaré, colonne vide quand la nature vaut pour tout le flux."""
    nature = signal.get('nature')
    if not nature:
        return []
    return list(nature.items()) if isinstance(nature, dict) else [('', nature)]


def validate_dataset_body(body: dict) -> list[str]:
    errs: list[str] = []
    if not isinstance(body, dict):
        return ["body 'dataset' doit être un dict"]

    # source ------------------------------------------------------------------
    src = body.get('source')
    if not isinstance(src, dict):
        errs.append("source manquant ou non-dict {type, ref}")
    else:
        if src.get('type') and src['type'] not in DATASET_SOURCES:
            errs.append(f"source.type '{src['type']}' inconnu (attendu: {', '.join(DATASET_SOURCES)})")
        if not src.get('ref'):
            errs.append("source.ref manquant (chemin/dossier/URI du jeu brut)")
        _validate_source_card(src, errs, derived=bool(body.get('derived_from')))
    _validate_card(body, errs)

    # signals -----------------------------------------------------------------
    # ⚠ `signals` N'EST PLUS OBLIGATOIRE (2026-08-26, `WAMA_DATA_WORLD §13.10`). Un corpus de
    # QUESTIONNAIRES — panel en ligne, passation papier, tests psychotechniques — n'a **aucun flux
    # temporel** : exiger `signals` non vide refusait une méthodologie entière, et c'était le
    # premier trou d'universalité mesuré du kind. La règle devient « au moins l'un des deux » : un
    # dataset décrit des flux, un plan d'expérience, ou les deux.
    # `subjects` s'y ajoute le 2026-12-04, pour la même raison : un jeu d'IMAGES n'a ni flux temporel
    # ni plan d'expérience ; ce qui le décrit est ce qu'il montre.
    dtypes = _valid_data_types()
    signals = body.get('signals')
    axes = body.get('axes')
    signal_ids: set = set()
    if not signals and not axes and not body.get('subjects'):
        errs.append("dataset vide : au moins 'signals' (flux typés), 'axes' (plan d'expérience) ou "
                    "'subjects' (ce que le jeu montre ou fait entendre)")
    if signals is not None and not isinstance(signals, list):
        errs.append("signals doit être une liste")
    elif isinstance(signals, list):
        for i, s in enumerate(signals):
            if not isinstance(s, dict):
                errs.append(f"signals[{i}] doit être un dict"); continue
            sid = s.get('id')
            if not sid:
                errs.append(f"signals[{i}] : 'id' manquant")
            else:
                if sid in signal_ids:
                    errs.append(f"signals : id '{sid}' dupliqué")
                signal_ids.add(sid)
            dt = s.get('data_type')
            if not dt:
                errs.append(f"signals[{sid or i}] : 'data_type' manquant")
            elif dt not in dtypes:
                errs.append(f"signals[{sid or i}] : data_type '{dt}' hors taxonomie ({', '.join(sorted(dtypes))})")
            for column, nature in signal_natures(s):
                if not isinstance(nature, str) or nature not in SIGNAL_NATURES:
                    errs.append(f"signals[{sid or i}].nature{f'.{column}' if column else ''} : '{nature}' "
                                f"inconnue (attendu: {', '.join(SIGNAL_NATURES)})")

    # reference_tables --------------------------------------------------------
    rts = body.get('reference_tables', {})
    if rts and not isinstance(rts, dict):
        errs.append("reference_tables doit être un dict {name: {...}}")
    elif isinstance(rts, dict):
        for name, tbl in rts.items():
            if not isinstance(tbl, dict):
                errs.append(f"reference_tables['{name}'] doit être un dict"); continue
            if 'values' not in tbl and 'mapping' not in tbl:
                errs.append(f"reference_tables['{name}'] exige 'values' (liste) ou 'mapping' (code→label)")

    # records (groupements de signaux) ----------------------------------------
    records = body.get('records', [])
    if records and not isinstance(records, list):
        errs.append("records doit être une liste")
    elif isinstance(records, list):
        for i, r in enumerate(records):
            if not isinstance(r, dict):
                errs.append(f"records[{i}] doit être un dict"); continue
            for ref in (r.get('signals') or []):
                if signal_ids and ref not in signal_ids:
                    errs.append(f"records[{r.get('id', i)}] référence un signal inconnu: '{ref}'")

    # axes — le PLAN D'EXPÉRIENCE (§13) -----------------------------------------
    if axes is not None:
        _validate_axes(axes, rts if isinstance(rts, dict) else {}, errs)
    return errs


register_kind(ManifestKind(
    kind='dataset',
    validate=validate_dataset_body,
    extract=None,      # AUTORÉ (pas de registre code) — le manifeste est l'origine
    description="Jeu de données brut typé (généralisation d'un modèle tiers) : source-agnostique + signals typés sur "
                "data_types + reference_tables (enums) + records + AXES (plan d'expérience : "
                "observation/factor/attribute, contains/crosses, manipulated — WAMA_DATA_WORLD §13). "
                "L'un des trois suffit, `signals`, `axes` ou `subjects` : un corpus de "
                "questionnaires n'a aucun flux temporel, un jeu d'images n'a pas de plan. FICHE du jeu (2026-12-04) : licence "
                "obligatoire ('' = non établie, 'inherited' = celle de ses sources), découpages et leur rôle, tâches, sujets, classes, "
                "dérivation, modèles qui l'ont vu, limites — lue par le registre des jeux et par la "
                "page des licences. Validate+store : un dataset est un "
                "ACCÈS (source.ref = arborescence serveur), pas un objet à instancier — aucun "
                "registre où écrire. Chantier ultérieur = un reader source-agnostique.",
))
