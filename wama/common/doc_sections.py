"""
Marquage des SECTIONS de la doc de construction — à qui elles parlent, quel genre de texte
elles sont, et si elles CONSTATENT ou VISENT (ROADMAP.md §25.1 ②).

POURQUOI (Fabien, 2026-09-11 — AGENTS.md §Trois docs, trois publics)

    Les docs développeur et utilisateur DÉRIVENT de la doc de construction. Pour les en extraire
    mécaniquement, chaque section de fond doit dire à qui elle s'adresse. Le marquage est par
    SECTION, pas par paragraphe : marquer finement est le coût connu de DITA, qui rend la source
    illisible — et la doc de construction doit rester lisible par ceux qui la lisent aujourd'hui.

SYNTAXE — sur la ligne qui suit un titre (lignes vides admises), invisible sur GitHub comme dans
le lecteur de doc :

    ## Ajouter un modèle
    <!-- WAMA:SECTION(audience=developpeur; type=guide; nature=constat; etat=✅) -->

    audience : developpeur, utilisateur — une ou plusieurs, séparées par des virgules. La doc de
               construction est la SOURCE : elle n'a pas à se déclarer.
    type     : tutoriel · guide · reference · explication (cadre Diátaxis). Le public ne suffit
               pas : une explication filtrée « utilisateur » reste une explication, pas un guide.
    nature   : constat · intention (AGENTS.md, règle CONSTAT / INTENTION).
    etat     : ✅ · 🔄 · ⏳.

    porte    : registre/clé, ou registre/clé/champ — plusieurs séparées par des virgules. Ce que
               la section DÉCRIT, tel qu'un registre le confirme (ROADMAP §25.1 ⑤, 2026-09-14).
               OBLIGATOIRE dès que la section parle à l'utilisateur : `doc_plans` ne l'y fait
               entrer que porte ouverte (`doc_plans.gate_closed`).

    Les quatre premières clés sont obligatoires. Une sous-section sans balise HÉRITE de celle de
    son parent — porte comprise ; une sous-section qui se redéclare redéclare TOUT.

LA DOUBLE VÉRIFICATION (proposition de Fabien, 2026-09-11)

    `nature` et `etat` se contrôlent l'un l'autre. Un CONSTAT est ✅ : un « constat ⏳ » affirme
    l'état présent de ce qui n'existe pas encore. Une INTENTION est 🔄 ou ⏳ : une « intention ✅ »
    est réalisée, à requalifier en constat. `check_docs` refuse les deux incohérences.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

TAG_PREFIX = '<!-- WAMA:SECTION('
_TAG = re.compile(r'^\s*<!-- WAMA:SECTION\((.*)\) -->\s*$')
_HEADING = re.compile(r'^(#{1,6})\s+(.+?)\s*#*\s*$')
_FENCE = re.compile(r'^\s*(`{3,}|~{3,})(.*)$')
#: Le NUMÉRO en tête d'un titre de section — « §10.6 — … », « 7ter. … », « 3.2 Le … ».
_NUMBER = re.compile(r'^\s*§?\s*(\d+[a-z]*(?:\.\d+[a-z]*)*)\.?(?=\s|$)', re.IGNORECASE)


def section_number(title: str) -> str:
    """Le numéro qui ouvre un titre de section (« 10.6 » pour « §10.6 — LE PIPELINE… »), en
    minuscules, sans `§` ; '' s'il n'en porte pas. Il DÉSIGNE la section quand le reste du titre
    est écrit de mémoire (`docs_corpus.read`, 2026-12-01)."""
    match = _NUMBER.match(title or '')
    return match.group(1).casefold() if match else ''


def code_fence(line: str, opened: str = '') -> Tuple[bool, str]:
    """La règle des blocs de code de Markdown (CommonMark §4.5), UNE fois pour tous les lecteurs
    de `.md` de WAMA : `(la ligne est une clôture, clôture encore ouverte après elle)`. `opened` est
    la clôture ouvrante en cours (« ``` », « ~~~~ »…), vide hors bloc.

    Une ligne de backticks ouvre un bloc seulement si la suite n'en contient AUCUN — « ```` ```html
    ```` retirée » est du code EN LIGNE en tête de paragraphe ; un bloc se ferme par le MÊME
    caractère, au moins aussi long, et rien d'autre. ⚠ Le défaut mesuré (2026-11-04, council sur
    les pipelines imbriqués) : la règle « toute ligne qui commence par ``` bascule » ouvrait un bloc
    à ROUTE l.4658 qui ne se fermait jamais — le lecteur de doc de l'assistant, le RAG des docs et
    `check_docs` ne voyaient plus rien après la §10.5 (33 sections sur un fichier de ~8 000 lignes)."""
    match = _FENCE.match(line)
    if not match:
        return False, opened
    marker, rest = match.group(1), match.group(2)
    if opened:
        if marker[0] == opened[0] and len(marker) >= len(opened) and not rest.strip():
            return True, ''
        return False, opened
    if marker[0] == '`' and '`' in rest:
        return False, ''
    return True, marker

#: ⚠ Les VALEURS sont un vocabulaire de DONNÉE, écrit dans les docs : elles ne se renomment pas
#: avec les identifiants (AGENTS.md §nommage, règle 3). `audience` reprend celui du catalogue.
AUDIENCES = ('developpeur', 'utilisateur')
TYPES = {
    'tutoriel': "apprendre en faisant",
    'guide': "accomplir une tâche précise",
    'reference': "décrire exactement ce qui existe",
    'explication': "faire comprendre le pourquoi",
}
NATURES = {'constat': "affirme l'état présent", 'intention': "vise une implémentation future"}
STATES = {'✅': 'livré', '🔄': 'en cours', '⏳': 'en attente'}
#: La double vérification : ce que chaque nature admet comme état.
STATES_BY_NATURE = {'constat': {'✅'}, 'intention': {'🔄', '⏳'}}
KEYS = ('audience', 'type', 'nature', 'etat')
OPTIONAL_KEYS = ('porte',)
_GATE = re.compile(r'^[a-z_]+/[\w.\-]+(?:/[\w.\-]+)?$')


@dataclass
class Section:
    title: str
    level: int
    #: Ligne du TITRE (1-indexée).
    line: int
    attrs: Dict[str, object] = field(default_factory=dict)
    #: Vrai si les attributs viennent d'un parent, faux si la section porte sa propre balise.
    inherited: bool = False
    #: Le texte PROPRE de la section, jusqu'au titre suivant (quel que soit son niveau).
    body: str = ''


def parse_attrs(raw: str) -> Tuple[Dict[str, object], List[str]]:
    """`audience=…; type=…` → attributs + erreurs (vocabulaire ET double vérification)."""
    attrs: Dict[str, object] = {}
    erreurs: List[str] = []
    for morceau in raw.split(';'):
        morceau = morceau.strip()
        if not morceau:
            continue
        cle, sep, valeur = morceau.partition('=')
        cle, valeur = cle.strip(), valeur.strip()
        if not sep or not valeur:
            erreurs.append(f"« {morceau} » : attendu clé=valeur")
        elif cle not in KEYS + OPTIONAL_KEYS:
            erreurs.append(f"clé « {cle} » inconnue (attendu : "
                           f"{', '.join(KEYS + OPTIONAL_KEYS)})")
        elif cle in attrs:
            erreurs.append(f"clé « {cle} » en double")
        else:
            attrs[cle] = valeur

    if 'audience' in attrs:
        publics = tuple(a.strip() for a in str(attrs['audience']).split(',') if a.strip())
        inconnus = [a for a in publics if a not in AUDIENCES]
        if inconnus or not publics:
            erreurs.append(f"audience {', '.join(inconnus) or '(vide)'} : attendu "
                           f"{', '.join(AUDIENCES)}")
        attrs['audience'] = publics
    if 'porte' in attrs:
        portes = tuple(p.strip() for p in str(attrs['porte']).split(',') if p.strip())
        mauvaises = [p for p in portes if not _GATE.match(p)]
        if mauvaises or not portes:
            erreurs.append(f"porte {', '.join(mauvaises) or '(vide)'} : attendu registre/clé "
                           f"ou registre/clé/champ")
        attrs['porte'] = portes
    elif 'utilisateur' in attrs.get('audience', ()):
        # Sans porte, rien ne dit ce que le registre devrait confirmer : le fragment entrerait
        # chez l'utilisateur sur la seule foi du texte — ce que la porte existe pour empêcher.
        erreurs.append("section pour l'utilisateur sans porte (porte=registre/clé) : rien ne "
                       "confirmerait ce qu'elle décrit")
    for cle, vocabulaire in (('type', TYPES), ('nature', NATURES), ('etat', STATES)):
        if cle in attrs and attrs[cle] not in vocabulaire:
            erreurs.append(f"{cle} « {attrs[cle]} » : attendu {' · '.join(vocabulaire)}")
    manquantes = [c for c in KEYS if c not in attrs]
    if manquantes:
        erreurs.append(f"clé(s) manquante(s) : {', '.join(manquantes)}")

    nature, etat = attrs.get('nature'), attrs.get('etat')
    if nature in STATES_BY_NATURE and etat in STATES and etat not in STATES_BY_NATURE[nature]:
        if nature == 'constat':
            erreurs.append(f"constat {etat} : un constat affirme l'état PRÉSENT — il est ✅, "
                           f"ou c'est une intention")
        else:
            erreurs.append("intention ✅ : elle est réalisée — à requalifier en constat")
    return attrs, erreurs


def sections(texte: str) -> Tuple[List[Section], List[Tuple[int, str]]]:
    """Les sections d'un `.md` avec leurs attributs (propres ou hérités) + les erreurs de
    marquage `(ligne, message)`. Les blocs de code sont ignorés : on y CITE la syntaxe."""
    out: List[Section] = []
    erreurs: List[Tuple[int, str]] = []
    pile: List[Tuple[int, Dict[str, object]]] = []   # (niveau, attributs) des ancêtres
    courante: Optional[Section] = None
    corps: List[str] = []
    dans_code = ''            # la clôture ouvrante du bloc de code en cours (`code_fence`)
    balise_admise = False     # vrai jusqu'à la 1ʳᵉ ligne non vide qui suit un titre

    def _clore():
        if courante is not None:
            courante.body = '\n'.join(corps).strip('\n')

    for i, ligne in enumerate(texte.splitlines(), 1):
        is_fence, open_after = code_fence(ligne, dans_code)
        if is_fence:
            dans_code = open_after
            balise_admise = False
            corps.append(ligne)
            continue
        if dans_code:
            corps.append(ligne)
            continue

        titre = _HEADING.match(ligne)
        if titre:
            _clore()
            niveau = len(titre.group(1))
            while pile and pile[-1][0] >= niveau:
                pile.pop()
            parent = pile[-1][1] if pile else {}
            courante = Section(title=titre.group(2).strip(), level=niveau, line=i,
                               attrs=dict(parent), inherited=bool(parent))
            out.append(courante)
            pile.append((niveau, courante.attrs))
            corps = []
            balise_admise = True
            continue

        balise = _TAG.match(ligne)
        if balise:
            if balise_admise and courante is not None:
                attrs, errs = parse_attrs(balise.group(1))
                erreurs += [(i, e) for e in errs]
                courante.attrs, courante.inherited = attrs, False
                pile[-1] = (courante.level, attrs)
            else:
                erreurs.append((i, "balise WAMA:SECTION hors de la ligne qui suit un titre"))
            balise_admise = False
            continue
        if TAG_PREFIX in ligne and '`' not in ligne:
            # Une balise écrite à côté de texte, ou non fermée, serait IGNORÉE en silence.
            erreurs.append((i, "balise WAMA:SECTION mal formée (seule sur sa ligne, fermée par -->)"))

        if ligne.strip():
            balise_admise = False
        corps.append(ligne)
    _clore()
    return out, erreurs


def extract(texte: str, audience: str, type_: Optional[str] = None) -> List[Section]:
    """Les sections destinées à un public (et à un type, si précisé), dans l'ordre du texte."""
    return [s for s in sections(texte)[0]
            if audience in s.attrs.get('audience', ())
            and (type_ is None or s.attrs.get('type') == type_)]
