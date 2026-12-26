"""
Vérifie MÉCANIQUEMENT que les docs de référence disent vrai sur le code.

Pourquoi cette commande existe (constat Fabien, 2026-08-02) : « à chaque session, des oublis,
des documents non lus ou lus partiellement, des réinventions, des fonctionnements concurrents
qui faussent la route tracée, alors que tout est consigné ». Le skill `/doc-sync` décrit déjà
le bon processus — mais un skill dépend de la DILIGENCE de celui qui le lance. Une commande,
elle, échoue.

C'est exactement le remède qui a marché pour la conformité : la grille est passée de booléens
déclarés à `check_app_conformity` (74 critères MESURÉS) parce que les statuts déclarés dérivent.
Même médecine appliquée aux docs.

  python manage.py check_docs              # rapport
  python manage.py check_docs --strict     # code de sortie 1 s'il reste des CASSÉ
  python manage.py check_docs --closes HEAD            # ce que ce commit a peut-être SOLDÉ
  python manage.py check_docs --closes message.txt     # la même lecture AVANT de commiter

NE FAIT PAS DOUBLON avec `check_app_conformity` : celle-ci mesure la conformité par APP
(facettes F1–F8) ; celle-là vérifie l'INTÉGRITÉ des références doc→code et doc→doc.

ÉTENDUE AUX SKILLS le 2026-08-27 (`.claude/skills/*/SKILL.md`). Pourquoi : l'audit du 26/08 a
trouvé que **8 des 11 skills portaient des chiffres ou des chemins faux**, dont `/brique` qui
envoyait explorer `common/data/`, package déporté vers `wama_data/` le 22/08. Aucune n'était
couverte par un contrôle — cette commande s'arrêtait aux `.md` de référence. Or **un skill est
de la doctrine EXÉCUTABLE** : un chemin mort dans un `.md` se discute, dans un skill il se fait
obéir, et la session suivante va chercher dans un dossier disparu.

CHIFFRE SANS SOURCE (2026-08-27) — la troisième famille, et la raison d'être de la deuxième
extension. Le contrôle des références ne voyait PAS le pire défaut du 26/08 : `/port-app`
annonçait « F6/F7/F8 : ZÉRO critère » alors que les 82 critères couvrent les 8 facettes. Aucune
référence n'était cassée — le chemin existait, le chiffre mentait.

Ce contrôle ne vérifie PAS la valeur (il faudrait lancer toutes les commandes, donc faire
dépendre un contrôle de tous les autres et confondre « la doc est périmée » avec « la commande
est cassée »). Il rend EXÉCUTABLE la doctrine déjà écrite : **un chiffre dans un skill, c'est LA
COMMANDE, pas la valeur**. Un nombre en position de constat (« 82 critères », « 10 apps », « 40 % »)
doit donc être accompagné, dans le MÊME énoncé, de l'une de ces trois sources :
  - la commande qui le produit, en backticks (`python manage.py …`, `pytest …`) ;
  - une DATE de relevé (« mesuré le 2026-08-26 ») — la valeur devient un fait d'histoire, pas
    une affirmation sur aujourd'hui ;
  - un bloc généré `WAMA:FAITS(...)` (`doc_facts`), où le chiffre est vrai par construction.
    ⚠ Rien à coder pour l'ouvrir aux skills : `FAITS` mappe un id vers un chemin relatif à
    BASE_DIR, et `.claude/skills/<nom>/SKILL.md` en est un.

Le verdict est un CLIQUET, pas un contrat dur (`CHIFFRES_SANS_SOURCE_ASSUMES`, nightly_scenarios) :
la dette existe au jour 1, et un rouge permanent est un rouge que plus personne ne lit.
"""
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from wama.common.docs_catalog import checked_paths, journal_paths

# Docs de référence — DÉRIVÉS du catalogue des docs depuis le 2026-09-11.
#
# Cette liste était écrite ICI à la main, en double de la table d'AGENTS.md (« un doc ajouté à
# la table s'ajoute ICI dans le même commit »). Le jour où le lecteur de doc en a demandé une
# troisième, les trois ont été ramenées à UNE déclaration : `wama/common/docs_catalog.py`. Un
# test y vérifie que la table d'AGENTS.md ne cite aucun doc non déclaré — ajouter un doc de
# référence, c'est donc l'ajouter là-bas, et il est contrôlé ici sans rien toucher.
# Historique des extensions (13/08 carte des mécanismes, 27/08 table complète, 09/09 découpe
# AGENTS/CLAUDE) : `git log -S "DOCS = ["` sur ce fichier.
DOCS = checked_paths()

#: Les skills sont DÉCOUVERTES, jamais énumérées ici. Une liste figée est exactement le défaut
#: que cette extension corrige : `/brique` listait un package disparu depuis quatre jours.
SKILLS_GLOB = '.claude/skills/*/SKILL.md'

# `chemin.py:123` ou `chemin.py:123-130`
REF_LIGNE = re.compile(r'`?([\w/\\.\-]+\.(?:py|js|html|css|sh|json|md)):(\d+)')
# Lien markdown vers un .md
LIEN_MD = re.compile(r'\[[^\]]+\]\(([^)\s#]+\.md)[^)]*\)')
# `chemin/vers/fichier.py` cité en backticks, sans numéro de ligne
REF_FICHIER = re.compile(r'`([\w/\\.\-]+\.(?:py|js|html|css|sh))`')
# `WAMA_LLM.md` ou `wama/common/README.md` cité en backticks. Ajouté le 2026-08-27 : les skills
# et les docs se renvoient massivement les uns aux autres SANS lien markdown (392 réfs dans les
# docs, 47 dans les skills) — c'était l'angle mort le plus large du contrôle.
REF_MD = re.compile(r'`([\w/\\.\-]+\.md)`')

#: Documents qui sont des JOURNAUX : ils consignent ce qui était vrai À UNE DATE (§REPRISE,
#: relevés d'audit datés). Y citer un `.md` depuis archivé ou supprimé n'est pas une erreur —
#: c'est le compte rendu exact de la mesure d'alors, et le « corriger » falsifierait l'archive.
#: Vécu le 2026-08-27 : le relevé « 8 fichiers orphelins » (PROJECT_STATUS:1151) en nommait
#: quatre depuis disparus, et les réécrire aurait effacé la mesure.
#:
#: La frontière est nette et ne vaut QUE pour les renvois `.md` : un document qui n'existe plus
#: est un fait d'histoire, un CHEMIN DE CODE qui n'existe plus est une affirmation sur le code
#: d'aujourd'hui. Les références de code de ces mêmes journaux restent donc contrôlées.
#:
#: Dérivé du catalogue des docs depuis le 2026-09-11 (champ `journal`) : c'est la déclaration du
#: document qui dit s'il est un journal, pas une seconde liste tenue ici.
JOURNAUX = journal_paths()

#: ── Famille « chiffre sans source » (skills seulement) ────────────────────────────────────
#: Noms COMPTABLES : un nombre ne devient un constat qu'accolé à ce qu'il compte. C'est ce qui
#: sépare « 82 critères » (une affirmation sur le code d'aujourd'hui, donc vérifiable, donc à
#: sourcer) de « §16.9 », « v2 », « F1–F8 » ou « 3 minutes » (aucune affirmation mesurable).
#: Restreindre par le NOM plutôt que d'exclure les faux positifs un à un : la liste des choses
#: que WAMA compte est courte et stable, celle des nombres qui ne comptent rien est infinie.
NOMS_COMPTABLES = (r"(?:crit[eè]res?|apps?|applications?|m[ée]canismes?|gabarits?|skills?|"
                   r"tests?|sc[ée]narios?|fonctions?|mod[eè]les?|fichiers?|endpoints?|outils?|"
                   r"pages?|documents?|r[ée]f[ée]rences?|commandes?|registres?|manifestes?|"
                   r"facettes?|briques?|adopteurs?|occurrences?)")
#: `zéro` compte comme un chiffre : LE défaut du 26/08 s'écrivait en toutes lettres (`/port-app`
#: annonçait « F6/F7/F8 : ZÉRO critère »). Un contrôle qui n'attrape pas le cas qui l'a motivé
#: n'aurait servi qu'à rassurer. `aucun` reste dehors — c'est une négation ordinaire, pas un
#: décompte, et l'inclure noierait la famille dans la prose.
CHIFFRE_AVANT = re.compile(r"\b(\d+|z[ée]ro)\s*(%|" + NOMS_COMPTABLES + r")\b", re.I)
CHIFFRE_APRES = re.compile(NOMS_COMPTABLES + r"\s*:\s*(\d+)\b", re.I)
#: Une SOURCE dans le même énoncé. `manage.py`/`pytest` en backticks = la commande qui produit
#: le chiffre ; une date = un relevé assumé (la valeur n'est plus présentée comme actuelle).
SOURCE_COMMANDE = re.compile(r"`[^`]*(?:manage\.py|pytest|python -m|rtk |git )[^`]*`")
SOURCE_DATEE = re.compile(r"20\d\d-\d\d-\d\d|\b\d\d/\d\d\b|mesur|relev|constat|au jour")
#: Un nombre écrit DANS du code (inline ou bloc) n'est pas un constat : c'est un argument, un
#: index, une valeur d'exemple. On dépouille avant de chercher — sinon la commande citée en
#: SOURCE se dénoncerait elle-même dès qu'elle porte un chiffre.
CODE_INLINE = re.compile(r"`[^`]*`")
#: Idem pour une CITATION : « j'ai rapporté un défaut dans les 11 apps » rapporte une parole —
#: souvent, dans ces skills, une erreur passée qu'on cite POUR l'avoir commise. Exiger sa source
#: reviendrait à demander de prouver un propos qu'on désavoue.
CITATION = re.compile(r"«[^»]*»")

#: Convention de nommage de la mémoire Claude. Vérifié le 2026-08-27 : 134 fichiers mémoire la
#: suivent, et AUCUN `.md` du dépôt — l'exclusion ne peut donc pas masquer une vraie référence.
_MEMOIRE = re.compile(r'^(project|reference|feedback|user)_[\w\-]+\.md$')


#: La mémoire Claude (`memory/*.md`, `MEMORY.md`, et les mêmes fichiers cités SANS leur dossier)
#: vit HORS du dépôt : la citer n'est pas une référence morte. Faux positif déjà documenté dans
#: le skill `/doc-sync`. Sans cette exclusion, le contrôle .md rendait 25 alertes sur 28 dans
#: cette seule classe — et « un contrôle qui crie au loup est pire que pas de contrôle ».
def _hors_depot(chemin):
    c = chemin.replace('\\', '/')
    return (c == 'MEMORY.md' or c.startswith('memory/')
            or bool(_MEMOIRE.match(c.rsplit('/', 1)[-1])))


#: Les CORPUS EXTERNES déclarés (`wama-dev-ai/corpus.py::CORPORA` — BIND, ComfyUI…) : une
#: référence `<corpus>:<chemin>[:<ligne>]` désigne un fichier de CE dépôt tiers, pas de WAMA. C'est
#: la forme que prescrit `/cartographie §5` (« référence rejouable `corpus:chemin` ») — le contrôle
#: l'ignorait : son motif `chemin.py:ligne` attrapait le chemin derrière le préfixe, et 13 faits de
#: la passe ComfyUI passaient pour des références mortes (2026-10-12). Noms lus par AST : le dossier
#: `wama-dev-ai` n'est pas un paquet (tiret-case), et lire une déclaration n'exécute rien.
def _corpus_externes(base) -> tuple:
    import ast
    try:
        arbre = ast.parse((base / 'wama-dev-ai' / 'corpus.py').read_text(encoding='utf-8'))
    except (OSError, SyntaxError):
        return ()
    for n in arbre.body:
        cible = n.target if isinstance(n, ast.AnnAssign) else (
            n.targets[0] if isinstance(n, ast.Assign) and len(n.targets) == 1 else None)
        if getattr(cible, 'id', '') == 'CORPORA' and isinstance(n.value, ast.Dict):
            return tuple(k.value for k in n.value.keys
                         if isinstance(k, ast.Constant) and isinstance(k.value, str))
    return ()


def _sans_refs_externes(ligne: str, motif) -> str:
    """La ligne, privée de ses références à un corpus externe (`motif` = `<corpus>:<chemin>`)."""
    return motif.sub(' ', ligne) if motif is not None else ligne


class Command(BaseCommand):
    help = "Vérifie que les références des docs de référence pointent sur du code qui existe."

    def add_arguments(self, parser):
        parser.add_argument('--strict', action='store_true',
                            help="Code de sortie 1 s'il reste des références CASSÉES.")
        parser.add_argument('--doc', help="Ne vérifier qu'un document (exclut les skills).")
        parser.add_argument('--skills', action='store_true',
                            help="Ne vérifier que `.claude/skills/*/SKILL.md`.")
        parser.add_argument('--carte', action='store_true',
                            help="CARTE des .md du dépôt : déclarés au catalogue, non déclarés, "
                                 "déclarés mais absents. À relever avant tout déplacement de la "
                                 "doc (ROADMAP §25.4) — une carte se MESURE le jour où l'on agit.")
        parser.add_argument('--closes', nargs='+', metavar='COMMIT|A..B|FICHIER',
                            help="Les lignes OUVERTES de toute la doc les plus proches d'un livrable "
                                 "(des commits, une plage, ou un fichier de message) : à ouvrir une à "
                                 "une, et à refermer SUR la ligne quand il les solde.")
        parser.add_argument('--limit', type=int, default=20,
                            help="Avec --closes : le nombre de lignes rendues par commit (20).")

    #: Hors carte PAR RÈGLE (décisions de Fabien, 2026-09-13). Ce ne sont pas des docs à ranger,
    #: et chaque famille est COMPTÉE en tête de carte : on voit ce qu'on écarte, rien n'est caché.
    HORS_CARTE = {
        # Consultables pour retrouver un oubli, mais on ne déclare pas une archive.
        'archives': lambda c: '/archive/' in f'/{c}',
        # Des consignes de prompt, pas de la doc : leur registre est `skills`.
        'skills de prompt (registre `skills`)': lambda c: c.startswith('wama/common/prompt_skills/'),
        # Contrôlés par `check_docs --skills` et `check_skills`.
        'skills Claude (`check_skills`)': lambda c: c.startswith('.claude/'),
        # Le README d'une librairie tierce n'est pas notre doc.
        'code tiers vendorisé': lambda c: c.startswith(('wama/static/vendors/', 'staticfiles/')),
    }

    def _carte(self, base):
        """Ce que le dépôt porte comme `.md`, confronté à ce que le catalogue déclare.

        Pourquoi une COMMANDE et pas un relevé à la main (demande de Fabien, 2026-09-12) : entre
        la décision de déplacer la doc et le geste, des sessions écrivent. Un inventaire recopié
        serait faux le jour où l'on s'en sert.

        ⚠ Ce que GIT SUIT, pas le disque (corrigé le 2026-09-13) : la 1ʳᵉ version parcourait le
        disque et listait des `.md` qui ne sont pas dans le dépôt — rapports d'audit gitignorés,
        jumelle de bac à sable, README des dépôts clonés dans `vendor/` — tout en masquant les
        README VERSIONNÉS d'un dossier exclu (`AI-models/`).
        """
        import subprocess

        from wama.common.docs_catalog import AUDIENCES, BY_PATH, DOCS

        w, s, warn = self.stdout.write, self.style.SUCCESS, self.style.WARNING
        try:
            brut = subprocess.run(['git', 'ls-files', '-z', '--', '*.md'], cwd=str(base),
                                  capture_output=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError) as exc:
            w(self.style.ERROR(f"git ls-files indisponible — carte impossible : {exc}"))
            return
        suivis = sorted(p for p in brut.decode('utf-8').split('\0')
                        if p and not p.startswith(('venv_linux/', 'venv_win/')))
        exclus = {nom: [c for c in suivis if regle(c)] for nom, regle in self.HORS_CARTE.items()}
        hors = {c for liste in exclus.values() for c in liste}
        trouves = [c for c in suivis if c not in hors]
        non_declares = [c for c in trouves if c not in BY_PATH]
        absents = [d.path for d in DOCS if not (base / d.path).is_file()]

        w(f"\n{'=' * 84}")
        w(f"CARTE DES .md SUIVIS PAR GIT  ({len(suivis)} suivis · {len(hors)} hors carte par règle "
          f"· {len(trouves) - len(non_declares)} déclarés · {len(non_declares)} non déclarés "
          f"· {len(absents)} déclarés mais ABSENTS)")
        w('=' * 84)
        for nom, liste in exclus.items():
            if liste:
                w(f"  hors carte — {nom} : {len(liste)}")

        for audience, libelle in AUDIENCES.items():
            docs = [d for d in DOCS if d.audience == audience]
            if not docs:
                continue
            w(f"\n{libelle} ({len(docs)})")
            for d in sorted(docs, key=lambda x: (x.family, x.path)):
                try:
                    n = len((base / d.path).read_text(encoding='utf-8',
                                                      errors='replace').splitlines())
                except OSError:
                    n = 0
                # ⚙ = dérivée (écrite par `doc_facts`) ; ⏳ disait « en attente », à tort.
                marque = '⚙' if d.plan else ('📓' if d.journal else '  ')
                w(f"  {marque} {d.family:<14} {d.path:<58} {n:>6} lignes")

        if absents:
            w(self.style.ERROR(f"\nDÉCLARÉS MAIS ABSENTS ({len(absents)}) :"))
            for c in absents:
                w(self.style.ERROR(f"  {c}"))
        if non_declares:
            w(warn(f"\nNON DÉCLARÉS AU CATALOGUE ({len(non_declares)}) — à déclarer, à archiver "
                   f"ou à assumer comme doc de module :"))
            par_dossier = {}
            for c in non_declares:
                par_dossier.setdefault(c.rsplit('/', 1)[0] if '/' in c else '.', []).append(c)
            for dossier, fichiers in sorted(par_dossier.items()):
                w(warn(f"  {dossier}/ ({len(fichiers)})"))
                for c in fichiers:
                    w(f"      {c.rsplit('/', 1)[-1]}")
        else:
            w(s("\nTout `.md` du dépôt est déclaré au catalogue."))

    def _git(self, base, *args):
        import subprocess

        done = subprocess.run(['git', *args], cwd=str(base), capture_output=True)
        if done.returncode:
            raise CommandError("--closes : ni un commit, ni une plage, ni un fichier — "
                               + done.stderr.decode('utf-8', 'replace').strip()[:200])
        return done.stdout.decode('utf-8', 'replace')

    def _deliverables(self, base, designated):
        """(nom, texte, lignes de doc qu'il a écrites) de chaque livrable : un message pas encore
        commité, un commit, une plage."""
        f = Path(designated) if Path(designated).is_absolute() else base / designated
        if designated and f.is_file():
            return [(f.name, f.read_text(encoding='utf-8', errors='replace'), ())]
        if not designated or designated.startswith('-'):
            raise CommandError(f"--closes : « {designated} » n'est ni un commit ni un fichier")
        one = [] if '..' in designated else ['-1']
        found = []
        for message in self._git(base, 'log', *one, '--format=%h %s%n%b%x00', designated, '--').split('\0'):
            if message.strip():
                sha, text = message.strip().split(' ', 1)
                diff = self._git(base, 'show', '--format=', '-U0', sha, '--', '*.md')
                found.append((message.strip().splitlines()[0], text,
                              {line[1:].strip() for line in diff.splitlines() if line[:1] == '+'}))
        return found

    def _closes(self, base, designated, limit):
        """Ce qu'un livrable a peut-être soldé. Les journaux n'y sont pas : leurs blocs datés ne se
        réécrivent pas, c'est le handoff qui les suit."""
        from wama.common.doc_open_items import Ranking, open_items

        w = self.stdout.write
        items = []
        for name in DOCS:
            f = base / name
            if name not in JOURNAUX and f.is_file():
                items += open_items(name, f.read_text(encoding='utf-8', errors='replace'))
        ranking = Ranking(items)
        w(f"{len(items)} énoncés ouverts dans la doc. Une ligne rendue n'est pas une ligne périmée : "
          f"l'ouvrir, lire son paragraphe, et si le livrable la solde, changer SA marque, avec la "
          f"date et le sha.")
        found = [one for name in designated for one in self._deliverables(base, name)]
        if not found:
            w("Aucun commit dans cette plage.")
        for label, text, written in found:
            w(self.style.SUCCESS(f"\n{label[:110]}"))
            for score, item in ranking.closest(text, max(limit, 0), written):
                w(f"  {score:5.2f}  {item.doc}:{item.line}  {item.opening[:120]}")

    # Index nom-de-fichier → chemins, construit UNE fois. La version précédente faisait un
    # glob('**/…') par référence non résolue : 300 s sur ce dépôt (venvs inclus).
    _index = None

    def _construire_index(self, base):
        # `os.walk` avec élagage EN PLACE : `rglob` descendait quand même dans AI-models/ et
        # media/ avant de filtrer, ce qui prenait plusieurs minutes sur /mnt/d (montage lent).
        import os
        # Élagage NOMINATIF à la racine seulement : exclure tout dossier nommé « manifests »
        # aurait aussi masqué `wama/common/manifests/` — c'est le bug qui faisait passer
        # `manifests/projection.py` pour une référence morte.
        # ⚠ `docs` RETIRÉ de cette liste le 2026-09-13, au déménagement de la doc dans
        # `docs/construction/` (ROADMAP §25.4) : les docs de référence vivent désormais là, et
        # tout ce qui les cite par leur NOM NU (commentaires, skills, champs `doc=`) ne se
        # résoudrait plus. Les archives y sont indexées aussi : leurs noms sont distincts.
        exclus_racine = {'venv_linux', 'venv_win', 'venvs', 'node_modules', 'staticfiles', 'AI-models',
                         'media', 'logs', 'manifests', 'htmlcov'}
        # `.md` indexé depuis le 2026-08-27 : sans lui, un doc cité par son seul nom
        # (`CAM_ANALYZER_CHANGELOG.md`, qui vit dans `wama_lab/cam_analyzer/`) passait pour mort.
        exts = ('.py', '.js', '.html', '.css', '.sh', '.json', '.md')
        index = {}
        for racine, dossiers, fichiers in os.walk(base):
            if Path(racine) == base:
                dossiers[:] = [d for d in dossiers
                               if d not in exclus_racine and not d.startswith('.')]
            else:
                dossiers[:] = [d for d in dossiers
                               if d not in ('__pycache__', 'node_modules') and not d.startswith('.')]
            for nom in fichiers:
                if nom.endswith(exts):
                    index.setdefault(nom, []).append(Path(racine) / nom)
        return index

    def _resoudre(self, base, chemin):
        """Un chemin cité peut être relatif à la racine, ou partiel (`common/utils/x.py`)."""
        chemin = chemin.replace('\\', '/')
        for essai in (base / chemin, base / 'wama' / chemin):
            if essai.exists():
                return essai
        if self._index is None:
            self._index = self._construire_index(base)
        candidats = [t for t in self._index.get(Path(chemin).name, [])
                     if str(t).replace('\\', '/').endswith(chemin)]
        if len(candidats) == 1:
            return candidats[0]
        # Plusieurs apps ont `utils/auto_model.py`, `backends/manager.py`… La doc s'appuie sur
        # le contexte de la phrase : c'est AMBIGU, pas cassé. Un contrôle qui crie au loup est
        # pire que pas de contrôle — c'est justement le reproche de sur-confiance.
        return 'AMBIGU' if candidats else None

    def handle(self, *args, **o):
        from django.conf import settings
        base = Path(settings.BASE_DIR)
        w, s, e, warn = self.stdout.write, self.style.SUCCESS, self.style.ERROR, self.style.WARNING

        # La CARTE est un INVENTAIRE, pas un contrôle d'intégrité : elle sort seule.
        if o.get('carte'):
            self._carte(base)
            return
        if o.get('closes') is not None:
            self._closes(base, o['closes'], o['limit'])
            return

        # Cibles = les .md de référence + les skills DÉCOUVERTES. `--doc` restreint aux docs ;
        # `--skills` restreint aux skills (utile après une passe sur `.claude/skills/`).
        cibles = []
        if not o.get('skills'):
            cibles += [(n, base / n) for n in ([o['doc']] if o.get('doc') else DOCS)]
        if not o.get('doc'):
            cibles += [(str(p.relative_to(base)).replace('\\', '/'), p)
                       for p in sorted(base.glob(SKILLS_GLOB))]

        casses, perimes, ambigus, chiffres, verifies = [], [], [], [], 0
        externes = _corpus_externes(base)
        motif_externe = (re.compile(r'\b(?:' + '|'.join(map(re.escape, externes))
                                    + r'):[\w/\\.\-]+(?::\d+(?:-\d+)?)?') if externes else None)

        for nom, f in cibles:
            if not f.exists():
                casses.append((nom, 0, f"document de référence ABSENT"))
                continue
            texte = f.read_text(encoding='utf-8', errors='replace')
            lignes = texte.splitlines()

            # Marquage des SECTIONS (2026-09-11, ROADMAP §25.1 ②) : vocabulaire, placement, et la
            # double vérification nature × état (un constat est ✅, une intention 🔄/⏳). Une
            # balise qu'on ne sait pas lire ferait sortir la section des docs dérivées EN SILENCE.
            if 'WAMA:SECTION(' in texte:
                from wama.common.doc_plans import gate_unverifiable
                from wama.common.doc_sections import sections as _sections
                verifies += 1
                _secs, _errs = _sections(texte)
                for num, msg in _errs:
                    casses.append((nom, num, f"section : {msg}"))
                # Une PORTE (⑤, 2026-09-14) qui vise un registre inconnu ou sans fiches ne
                # confirmera jamais rien : le fragment resterait retenu sans qu'on sache pourquoi.
                for _s in _secs:
                    if not _s.inherited:
                        for _p in _s.attrs.get('porte', ()):
                            _m = gate_unverifiable(_p)
                            if _m:
                                casses.append((nom, _s.line, f"section : {_m}"))

            # Lignes NEUTRALISÉES pour la famille « chiffre » : un bloc de code montre une
            # commande (ses chiffres sont des arguments), un bloc `WAMA:FAITS` est généré donc
            # vrai par construction. Calculé d'un coup : l'état est séquentiel, pas local.
            neutres = set()
            if f.name == 'SKILL.md':
                from wama.common.doc_sections import code_fence
                fence, faits = '', False
                for j, l in enumerate(lignes, 1):
                    is_fence, open_after = code_fence(l, fence)
                    if '/WAMA:FAITS(' in l:
                        faits, marque = False, True
                    elif 'WAMA:FAITS(' in l:
                        faits, marque = True, True
                    else:
                        marque = False
                    if fence or faits or is_fence or marque:
                        neutres.add(j)
                    fence = open_after

            # Invariant propre aux skills : le `name:` du frontmatter DOIT valoir le nom du
            # dossier, sinon le skill ne s'invoque pas sous le nom qu'on croit. Vérifié à la
            # main le 26/08 (les 11 étaient bonnes) — donc à mécaniser, pas à re-vérifier.
            if f.name == 'SKILL.md':
                verifies += 1
                attendu = f.parent.name
                m = re.search(r'^name:\s*(.+?)\s*$', texte[:texte.find('\n---', 3) + 1
                                                          if texte.startswith('---') else 0],
                              re.M)
                if not m:
                    casses.append((nom, 1, "frontmatter sans `name:`"))
                elif m.group(1) != attendu:
                    casses.append((nom, 1, f"`name: {m.group(1)}` ≠ dossier `{attendu}`"))

            for i, ligne in enumerate(lignes, 1):
                # Une référence peut désigner un fichier VOLONTAIREMENT absent : cible d'un
                # chantier, fichier supprimé, plan remplacé, patch appliqué dans un venv.
                # Le doc le dit — parfois sur la ligne SUIVANTE (constaté sur
                # PROJECT_STATUS:1040, dont le « SUPPRIMÉ » est en 1041).
                #
                # La fenêtre était ±1 ; élargie en arrière à la PUCE ENTIÈRE le 2026-08-27. Une
                # puce qui énumère cinq documents archivés porte son « (archivés `docs/construction/archive/`) »
                # en tête : au 5ᵉ, trois lignes plus bas, le qualificatif était hors fenêtre et le
                # contrôle criait au loup (vécu : WAMA_APP_GENERATION_ROUTE:1007). Un qualificatif
                # vaut pour l'ÉNONCÉ, pas pour la ligne physique où le retour à la ligne est tombé.
                debut = i - 1
                while debut > 0:
                    prec = lignes[debut - 1]
                    if not prec.strip() or prec.lstrip()[:1] in ('-', '*', '|', '#', '>'):
                        break
                    debut -= 1
                voisinage = ' '.join(lignes[max(0, debut - 1):i + 1]).lower()
                # 'renommé' / 'ex-`' ajoutés le 2026-08-27 avec le contrôle des `.md` : un doc
                # renommé reste cité sous son ancien nom, VOLONTAIREMENT, pour que la recherche
                # aboutisse (`PROMPT_PIPELINE.md` → `WAMA_IA_TRANSVERSE.md` → `WAMA_LLM.md`).
                # 'ex-`' porte le backtick : 'ex-' seul matcherait « exemple », « existe »…
                intentionnel = any(m in voisinage for m in (
                    'supprimé', 'supprime', 'remplacé', 'remplace par', 'à créer', 'a creer',
                    'cible :', 'cible:', 'à faire', 'archivé', 'archive', 'n\'existe',
                    'site-packages', 'venv_', 'ancien plan', '~~',
                    'renommé', 'renomme', 'ex-`'))
                # ── chiffre sans source (skills seulement) ────────────────
                # Placé AVANT le filtre `intentionnel` : « supprimé »/« archivé » excusent une
                # RÉFÉRENCE morte, jamais un chiffre non sourcé — ce sont deux familles.
                if f.name == 'SKILL.md' and i not in neutres:
                    nu = CITATION.sub(' ', CODE_INLINE.sub(' ', ligne))
                    trouves = [f"{n} {u}" for n, u in CHIFFRE_AVANT.findall(nu)]
                    trouves += [f"{n} (après nom)" for n in CHIFFRE_APRES.findall(nu)]
                    if trouves:
                        verifies += len(trouves)
                        if not (SOURCE_COMMANDE.search(voisinage)
                                or SOURCE_DATEE.search(voisinage)):
                            chiffres.append((nom, i, ', '.join(dict.fromkeys(trouves))[:96]))

                if intentionnel:
                    continue
                # Les références à un corpus EXTERNE déclaré ne sont pas des chemins de WAMA.
                ligne = _sans_refs_externes(ligne, motif_externe)
                # ── liens vers d'autres .md ────────────────────────────────
                for cible in LIEN_MD.findall(ligne):
                    if _hors_depot(cible):
                        continue
                    verifies += 1
                    # Un lien markdown se résout depuis le DOSSIER du document (c'est ce que
                    # font GitHub et le lecteur de doc), la racine restant admise pour les docs
                    # qui l'écrivent ainsi. Racine SEULE jusqu'au 2026-09-11 : muet tant que
                    # tous les docs contrôlés vivaient à la racine, 9 faux « morts » le jour où
                    # le README de cam_analyzer (liens vers ses voisins) est entré dans la liste.
                    c = cible.replace('\\', '/')
                    if not ((base / c).exists() or (f.parent / c).exists()):
                        casses.append((nom, i, f"lien .md mort → {cible}"))

                # ── .md cités en backticks ────────────────────────────────
                for cible in REF_MD.findall(ligne) if nom not in JOURNAUX else ():
                    if _hors_depot(cible):
                        continue
                    verifies += 1
                    r = self._resoudre(base, cible)
                    if r == 'AMBIGU':
                        ambigus.append((nom, i, cible))
                    elif r is None:
                        casses.append((nom, i, f"doc inexistant → {cible}"))

                # ── références fichier:ligne ──────────────────────────────
                for chemin, num in REF_LIGNE.findall(ligne):
                    if chemin.endswith('.md'):
                        continue
                    verifies += 1
                    cible = self._resoudre(base, chemin)
                    if cible == 'AMBIGU':
                        ambigus.append((nom, i, f"{chemin}:{num}"))
                        continue
                    if cible is None:
                        casses.append((nom, i, f"fichier inexistant → {chemin}:{num}"))
                        continue
                    try:
                        n = len(cible.read_text(encoding='utf-8', errors='replace').splitlines())
                    except Exception:
                        continue
                    if int(num) > n:
                        perimes.append((nom, i, f"{chemin}:{num} — le fichier n'a que {n} lignes"))

                # ── fichiers cités sans numéro ────────────────────────────
                for chemin in REF_FICHIER.findall(ligne):
                    if '/' not in chemin and '\\' not in chemin:
                        continue          # nom nu (ex. `models.py`) : trop ambigu
                    verifies += 1
                    r = self._resoudre(base, chemin)
                    if r == 'AMBIGU':
                        ambigus.append((nom, i, chemin))
                    elif r is None:
                        casses.append((nom, i, f"fichier inexistant → {chemin}"))

        nb_sk = sum(1 for n, _ in cibles if n.endswith('SKILL.md'))
        w(f"\n{'=' * 84}")
        w(f"INTÉGRITÉ DOCS+SKILLS → CODE  ({len(cibles) - nb_sk} documents, {nb_sk} skills, "
          f"{verifies} références vérifiées)")
        w('=' * 84)

        if casses:
            w(e(f"\nCASSÉ ({len(casses)}) — la référence ne pointe sur rien :"))
            for doc, i, msg in casses:
                w(e(f"  {doc}:{i}  {msg}"))
        if perimes:
            w(warn(f"\nPÉRIMÉ ({len(perimes)}) — le fichier existe, la ligne n'existe plus :"))
            for doc, i, msg in perimes:
                w(warn(f"  {doc}:{i}  {msg}"))
        if chiffres:
            w(warn(f"\nCHIFFRE SANS SOURCE ({len(chiffres)}) — un skill est de la doctrine "
                   f"EXÉCUTABLE : accompagner de la COMMANDE, ou dater le relevé :"))
            for doc, i, msg in chiffres:
                w(warn(f"  {doc}:{i}  {msg}"))
        if not casses and not perimes:
            w(s("\nAucune référence cassée ni périmée."))

        w("")
        w(f"Bilan : {len(casses)} cassée(s), {len(perimes)} périmée(s) sur {verifies} vérifiée(s).")
        # Ligne SÉPARÉE, et non un 3ᵉ terme du Bilan : le scénario nocturne parse le Bilan par
        # motif depuis le 18/08, et lui ajouter un terme aurait cassé une garde en en posant une.
        w(f"Chiffres sans source : {len(chiffres)} (skills).")
        # `--strict` ne tombe QUE sur les cassées : la famille « chiffre » est un cliquet porté
        # par le scénario nocturne (`CHIFFRES_SANS_SOURCE_ASSUMES`), pas un contrat dur — sinon
        # la commande naîtrait rouge et cesserait d'être lue.
        if o['strict'] and casses:
            raise SystemExit(1)
