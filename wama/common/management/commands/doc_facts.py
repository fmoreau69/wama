"""
doc_facts — régénère la COUCHE FACTUELLE des .md de référence (ROADMAP §16.9 ①).

La frontière est nette et NE DOIT PAS bouger :
  - reste écrit à la main : l'intention, les décisions, le pourquoi, les pièges ;
  - se génère : les chiffres et tableaux d'adoption (outils décrits, références de
    modèles résolvables, couverture du round-trip), aujourd'hui recopiés à la main
    et donc périssables — et déjà inventés une fois (« 31/42 » déduit, réel : 91/91).

Mécanisme : blocs délimités dans des .md EXISTANTS (jamais de nouveau fichier),
régénérés en place, `--check` refuse un bloc périmé. Aucun chiffre n'est plus saisi
à la main — donc plus inventable. Ne pas généraliser au-delà : un doc entièrement
généré perdrait ce qui fait sa valeur.

Marqueurs (dans le .md) :
    <!-- WAMA:FAITS(id) — généré par « python manage.py doc_facts », ne pas éditer -->
    …contenu régénéré…
    <!-- /WAMA:FAITS(id) -->

Faits EN LIGNE (2026-09-11, ROADMAP §25 ①) — la même idée, sans fonction par fait :
    <!-- WAMA:FAIT(registre/clé/champ) -->valeur<!-- /WAMA:FAIT -->
    résolus depuis `Registry.entries` (`common/fact_tags.py`), dans toutes les docs du catalogue
    et les skills. Une balise qui ne se résout pas est CASSÉE : `--check` échoue.

Usage :
    python manage.py doc_facts                # régénère tous les blocs en place
    python manage.py doc_facts --check        # code sortie 1 si un bloc est périmé
    python manage.py doc_facts --only outils  # un seul fait
"""
import re
from pathlib import Path

from django.core.management.base import BaseCommand


# ── Faits : chaque fonction rend le CONTENU markdown du bloc (déterministe, trié) ──

def _fait_outils():
    """Surface outils : registre, par origine, descriptions dérivées, arguments documentés —
    lus au registre `tools` (`registries_builtin`), jamais recalculés à côté."""
    from wama.common.fact_tags import entries
    from wama.common.registries_builtin import TOOL_ORIGIN_EXTERNAL, TOOL_ORIGIN_LABELS
    from wama.common.sandbox import ORIGIN_BORN, ORIGIN_TWIN
    from wama.tool_api import tool_descriptions
    # Les outils du BAC À SABLE (jumelles et apps nées d'un manifeste, triade injectée —
    # `inject_sandbox_registry`) sont hors du compte : le bac à sable est gitignoré, et un fait
    # écrit dans une doc versionnée doit valoir sur un clone comme sur ce disque (2026-10-12 — la
    # triade portée des sept apps faisait passer 84 à 96 sans un outil réel de plus ; même règle
    # que le budget de langue). Le registre `tools`, lui, les compte à l'exécution.
    sandbox = (ORIGIN_TWIN, ORIGIN_BORN)
    tools = entries('tools')
    # Ceux des programmes externes (MCP) aussi : ils dépendent de ce que CETTE instance a branché.
    real = {name for name, e in tools.items() if e['origin'] not in (*sandbox, TOOL_ORIGIN_EXTERNAL)}
    by_origin = {}
    for name in real:
        by_origin[tools[name]['origin']] = by_origin.get(tools[name]['origin'], 0) + 1
    split = ' · '.join(f"{TOOL_ORIGIN_LABELS.get(origin, origin)} : {count}"
                       for origin, count in sorted(by_origin.items(), key=lambda kv: -kv[1]))
    desc = {name: d for name, d in tool_descriptions().items() if name in real}
    decrits = sum(1 for d in desc.values() if (d.get('description') or '').strip())
    args = sum(len(d.get('args') or {}) for d in desc.values())
    return (
        f"- Outils au registre (`TOOL_REGISTRY`), hors bac à sable : **{len(real)}** — {split}\n"
        f"- Outils décrits (`tool_descriptions()`, dérivé) : **{decrits}/{len(desc)}**\n"
        f"- Arguments documentés (types/choix/bornes/défauts) : **{args}**\n"
        f"- Les {' et les '.join(TOOL_ORIGIN_LABELS[o] for o in sandbox)} ajoutent leurs outils "
        f"là où le bac à sable est installé (gitignoré) : le registre « Outils de l'assistant » "
        f"(`tools`) les compte à l'exécution, ce fait non"
    )


def _fait_modeles():
    """Références de modèles du corpus, résolues contre le catalogue AIModel."""
    import json
    from django.conf import settings
    from wama.model_manager.models import AIModel

    connues = set(AIModel.objects.values_list('model_key', flat=True))
    dossier = Path(settings.BASE_DIR) / 'manifests' / 'apps'
    total, resolues, pendantes = 0, 0, []
    fichiers = sorted(dossier.glob('*.json'))
    for f in fichiers:
        body = (json.loads(f.read_text(encoding='utf-8')).get('body') or {})
        for cle in ((body.get('models') or {}).get('catalog_keys') or []):
            total += 1
            if cle in connues:
                resolues += 1
            else:
                pendantes.append(f"{f.stem}:{cle}")
    lignes = [
        f"- Manifestes du corpus (`manifests/apps/`) : **{len(fichiers)}**",
        f"- Références de modèles (`body.models.catalog_keys`) : **{resolues}/{total} résolvables**"
        f" contre le catalogue `AIModel.model_key`",
    ]
    if pendantes:
        lignes.append(f"- ⚠ Pendantes : {', '.join(sorted(pendantes)[:10])}")
    return '\n'.join(lignes)


def _fait_roundtrip():
    """Tableau par app : couverture de projection, fidélité, verdict — via _roundtrip."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.management.commands.manifest_roundtrip import Command as Roundtrip
    from wama.common.sandbox import non_sandbox_apps

    rt = Roundtrip()
    lignes = ["| App | Facettes | Projetables | Fidélité | Validation |",
              "|---|---|---|---|---|"]
    # Jumelles bac à sable exclues (même règle que conformité/export — fuite mesurée 18/08).
    for app_id in non_sandbox_apps(APP_CATALOG):
        r = rt._roundtrip(app_id)
        if 'erreur' in r:
            lignes.append(f"| {app_id} | — | — | — | {r['erreur']} |")
            continue
        fid = '✅ aucun écart' if not r['ecarts_fidelite'] else f"❌ {len(r['ecarts_fidelite'])} écart(s)"
        val = '✅ OK' if not r['erreurs_validation'] else f"❌ {len(r['erreurs_validation'])} erreur(s)"
        lignes.append(f"| {app_id} | {len(r['facettes_extraites'])} "
                      f"| {r['couverture_projection']} | {fid} | {val} |")
    return '\n'.join(lignes)


#: Dossiers jamais parcourus pour compter les consommateurs (mêmes exclusions d'esprit que
#: `check_redundancy`) : code vendored, artefacts, et l'arbre de dépendances. Sans cet élagage
#: le comptage part sur des dizaines de milliers de fichiers — la leçon `/mnt/d` de `check_docs`.
_DOSSIERS_EXCLUS = {
    'venv_win', 'venv_linux', 'venvs', 'node_modules', '.git', 'migrations', 'staticfiles',
    'static', 'media', 'logs', 'AI-models', '__pycache__', 'wama-dev-ai', 'patches',
    'musetalk', 'codeformer',   # vendored upstream
}


def _modules_python(base):
    """Chemins .py de NOTRE code (relatifs à base), vendored et artefacts élagués."""
    import os

    for racine in ('wama', 'wama_lab'):
        depart = base / racine
        if not depart.is_dir():
            continue
        for dossier, sous, fichiers in os.walk(depart):
            sous[:] = [d for d in sous if d not in _DOSSIERS_EXCLUS]
            for f in fichiers:
                if f.endswith('.py'):
                    yield Path(dossier, f).relative_to(base).as_posix()


def _sources_front(base):
    """Chemins .html/.js de NOTRE front (templates + static d'app), relatifs à base.

    Corpus des CONSOMMATEURS des briques front (js/partials déclarés au registre) : une brique
    est consommée par la balise <script>/l'include qui la référence, pas par un import Python.
    `staticfiles/` (copies collectées) reste élagué — compter une copie mentirait — et
    `vendors/` (libs tierces vendorées) aussi ; `static` est réadmis, c'est là que vit le front.
    """
    import os

    exclus = (_DOSSIERS_EXCLUS - {'static'}) | {'vendors'}
    for racine in ('wama', 'wama_lab'):
        depart = base / racine
        if not depart.is_dir():
            continue
        for dossier, sous, fichiers in os.walk(depart):
            sous[:] = [d for d in sous if d not in exclus]
            for f in fichiers:
                if f.endswith(('.html', '.js')):
                    yield Path(dossier, f).relative_to(base).as_posix()


def _fait_mecanismes():
    """
    Carte des mécanismes transversaux + les trois formes d'oubli.

    Le registre (`common/mecanismes.py`) est la SOURCE ; ce bloc n'en est que le rendu. On
    compte les consommateurs par l'IMPORT du module — un mécanisme que personne n'importe est
    une brique morte, et c'est le cas qu'on veut voir sans avoir à le chercher à la main.
    """
    import re
    from django.conf import settings

    from wama.common.mecanismes import ASSUMED_LOCAL, MECHANISMS

    base = Path(settings.BASE_DIR)
    # Balayage d'adoption : la logique vivait ICI en closure, elle a un 2ᵉ consommateur depuis
    # le 19/08 (contrôle de jonction mécanismes↔grille) → extraite dans le commun plutôt que
    # dupliquée. Le rendu ci-dessous est INCHANGÉ (fidélité vérifiée par `doc_facts --check`).
    # Forme d'import : la forme `from wama.common.services import mecanismes_scan` ÉCHAPPAIT au
    # détecteur de consommateurs jusqu'au 2026-10-17 (le module apparaissait « sans
    # consommateur », mesuré 19/08) ; elle est vue depuis, avec les imports relatifs RÉSOLUS
    # (`mecanismes_scan.consumers`).
    from wama.common.services.mecanismes_scan import (load_sources, consumers,
                                                      orphan_criteria,
                                                      mechanisms_without_criterion, python_modules)

    modules = list(python_modules(base))
    sources = load_sources(base)

    def _consumers(mechanism):
        return consumers(mechanism, sources)

    # Une sous-table par DOMAINE (ordre du registre) : un tableau unique de 60+ lignes ne se
    # lit pas — demande Fabien du 2026-08-13 en intégrant la couche UI générée.
    lignes = []
    orphelins = []
    #: Sans consommateur, mais DÉCLARÉ tel (champ `standalone`) : point d'entrée de process ou
    #: intention consignée. Séparé des orphelins depuis le 2026-09-19 — les mélanger accusait
    #: `bench`, `mcp_server` et `qc` d'être des briques mortes alors qu'aucun des trois ne l'est.
    autonomes = []
    absents = []
    domaines = []
    for m in MECHANISMS:
        if m.domain not in domaines:
            domaines.append(m.domain)
    for dom in domaines:
        du_domaine = sorted((m for m in MECHANISMS if m.domain == dom), key=lambda x: x.name)
        lignes.append(f"\n#### {dom or 'Sans domaine'} ({len(du_domaine)})\n")
        lignes.append("| Mécanisme | Rôle | Domicile | Doc de référence | Consommateurs |")
        lignes.append("|---|---|---|---|---|")
        for m in du_domaine:
            existe = (base / m.home).exists()
            if not existe:
                absents.append(f"{m.key} → {m.home}")
            conso = _consumers(m) if existe else []
            if existe and not conso:
                (autonomes if m.standalone else orphelins).append(f"`{m.key}` ({m.home})")
            doc = f"`{m.doc}`" if m.doc else "—"
            etat = (str(len(conso)) if conso
                    else ("— *(autonome)*" if m.standalone and existe
                          else ("⚠ **0**" if existe else "❌ absent")))
            lignes.append(f"| **{m.name}** | {m.role} | `{m.home}` | {doc} | {etat} |")

    # Modules de `common/` non rattachés : la réponse mécanique à « qu'ai-je oublié de tracer ».
    # ASSUMED_LOCAL en est soustrait (assumer est un acte DÉCLARÉ avec raison, pas un oubli) —
    # sans cette soustraction la liste ne pouvait jamais converger et cessait d'être lue (45
    # noms au 2026-08-13). Deux gardes d'honnêteté : un module à la fois assumé ET déclaré est
    # une contradiction ; un assumé dont le fichier a disparu est une entrée périmée.
    declares = {m.home for m in MECHANISMS} | {a for m in MECHANISMS for a in m.annexes}
    # `wama/common/backends/` ajouté le 2026-08-13 : il manquait, et c'est ce qui a rendu
    # INVISIBLE de la carte la brique qui ALIMENTE tout le suivi des modèles
    # (`BaseModelBackend` et ses trois enveloppes). Un dossier hors balayage ne produit
    # aucun signal — ni « non rattaché », ni rien : le trou était silencieux.
    # `wama/common/static/common/js/` ajouté le 2026-08-19 — MÊME leçon, côté FRONT cette fois :
    # le balayage ne regardait que des dossiers Python, donc 4 briques communes vivaient hors
    # carte sans le moindre signal, dont les DEUX du transport (`wama-audio-player.js`,
    # `wama-shuttle.js`). Une brique front invisible de la carte l'est aussi de la jonction avec
    # la grille : personne ne pouvait voir qu'aucun critère ne les vérifiait.
    # `wama/common/memory/` ajouté le 2026-08-21 — TROISIÈME occurrence de la même leçon, et
    # trouvée en la cherchant : la brique mémoire a été écrite en 5 modules (`store`, `embed`,
    # `project`, `index`, `dev_ai`) dans un dossier HORS de cette liste. Le contrôle annonçait
    # donc « modules non rattachés : 0 » alors que 4 d'entre eux n'étaient déclarés nulle part.
    # Une liste blanche ne voit jamais le trou qui est hors de sa liste : tout nouveau dossier
    # de briques communes doit être ajouté ICI le jour où il est créé, sinon il naît invisible.
    # `wama/common/tts/` ajouté le 2026-08-28 — QUATRIÈME occurrence, trouvée en y DÉPOSANT une
    # brique (`ui_meta.py`, extraite de synthesizer au 2ᵉ consommateur) : le dossier existait
    # depuis le service TTS et portait déjà `constants.py`/`voices.py`/`client.py`, tous hors
    # balayage. La leçon ne s'apprend donc pas une fois pour toutes — elle se REJOUE à chaque
    # dossier créé. Le geste juste n'est pas « se souvenir d'ajouter », c'est **ajouter la ligne
    # dans le même commit que le premier fichier du dossier**.
    # `wama/common/manifests/` et `wama/common/templatetags/` ajoutés le 2026-08-31 —
    # CINQUIÈME occurrence, trouvée par AUDIT et non par dépôt : la chaîne codegen entière
    # (7 gabarits, le dossier le plus actif du dépôt) était hors carte SANS AUCUN SIGNAL,
    # au moment même où elle produisait converter_01. La leçon ci-dessus tient : un dossier
    # hors balayage naît invisible, et l'audit est un filet bien plus lent que le commit.
    dossiers_balayes = ('wama/common/services/', 'wama/common/utils/',
                        'wama/common/backends/',
                        'wama/common/memory/',
                        'wama/common/tts/',
                        'wama/common/vectors/',
                        'wama/common/privacy/',
                        'wama/common/manifests/',
                        'wama/common/templatetags/',
                        'wama/common/static/common/js/',
                        'wama/model_manager/services/', 'wama/studio/services/')
    # `modules` ne contient que du .py : le front est balayé à part (mêmes exclusions).
    balayables = list(modules) + [rel for rel in sources
                                  if rel.startswith('wama/common/static/common/js/')]
    candidats = sorted(
        rel for rel in balayables
        if rel.startswith(dossiers_balayes)
        and not rel.endswith('__init__.py') and rel not in declares
        and rel not in ASSUMED_LOCAL
    )
    contradictions = sorted(set(ASSUMED_LOCAL) & declares)
    assumes_perimes = sorted(p for p in ASSUMED_LOCAL if not (base / p).exists())

    lignes.append("")
    _trous = mechanisms_without_criterion(sources)
    lignes.append(f"**Mécanismes déclarés : {len(MECHANISMS)}** · "
                  f"domiciles absents : {len(absents)} · sans consommateur : {len(orphelins)} "f"(+ {len(autonomes)} autonomes DÉCLARÉS) · "
                  f"assumés locaux : {len(ASSUMED_LOCAL)} · "
                  f"modules balayés non rattachés : {len(candidats)} · "
                  f"**de niveau app sans critère de grille : {len(_trous)}**")
    if contradictions:
        lignes.append(f"- ❌ **Assumé ET déclaré** (contradiction, retirer d'un des deux) : "
                      + ', '.join(f"`{c}`" for c in contradictions))
    if assumes_perimes:
        lignes.append(f"- ❌ **Assumé dont le fichier a disparu** (entrée périmée d'ASSUMED_LOCAL) : "
                      + ', '.join(f"`{c}`" for c in assumes_perimes))
    if absents:
        lignes.append(f"- ❌ **Domicile introuvable** : {', '.join(absents)}")
    if orphelins:
        lignes.append(f"- ⚠ **Sans consommateur** (brique morte ou pas encore adoptée) : "
                      f"{', '.join(orphelins)}")
    if autonomes:
        lignes.append("- ℹ️ **Sans consommateur, et c'est DÉCLARÉ** (point d'entrée de process, "
                      "ou intention consignée — pas du code mort) :")
        for m in MECHANISMS:
            if m.standalone and (base / m.home).exists() and not _consumers(m):
                lignes.append(f"  - `{m.key}` — {m.standalone}")

    # 4ᵉ FORME D'OUBLI (jonction mécanismes↔grille, décision Fabien 19/08) : un mécanisme
    # ADOPTÉ PAR DES APPS que la grille de conformité ne vérifie nulle part. C'est le trou qui
    # laisse une app sortir à 100 % sans avoir adopté la brique — mesuré sur `card_gear`,
    # annoncé « porté aux 9 apps » alors que 8 l'exposent et que transcriber/anonymizer
    # écrivent encore leurs data-* à la main. Les mécanismes d'INFRASTRUCTURE (aucune app ne
    # les consomme : bench, mirror_sync, retention…) en sont exclus mécaniquement — un critère
    # par app n'y aurait aucun sens ; c'est ce qui remplace un seuil arbitraire.
    # La MÊME mesure que `_trous` ci-dessus : la rejouer coûtait une matrice d'adoption entière
    # de plus (28 s avant le préfiltre de `consommateurs`, mesuré le 2026-09-14).
    trous_grille = _trous
    orphelins_liaison = orphan_criteria()
    if orphelins_liaison:
        lignes.append(f"- ❌ **Liaison de critère cassée** (clé absente du registre — la "
                      f"jonction est inerte) : "
                      + ', '.join(f"`{c}`" for c in orphelins_liaison))
    if trous_grille:
        lignes.append(f"\n<details><summary>⚠ <b>{len(trous_grille)} mécanisme(s) de niveau "
                      f"app SANS critère de grille</b> — adoptés par des apps, vérifiés par "
                      f"aucun critère (<code>Criterion.mechanism</code>) : une app peut sortir "
                      f"à 100 % sans les avoir adoptés</summary>\n")
        lignes.append("| Mécanisme | Adopté par | Domicile |")
        lignes.append("|---|---|---|")
        for m, apps in trous_grille:
            lignes.append(f"| `{m.key}` — {m.name} | **{len(apps)}** app(s) : "
                          f"{', '.join(apps)} | `{m.home}` |")
        lignes.append("\n</details>")
    if candidats:
        # Rendu en liste par dossier plutôt qu'en paragraphe : c'est un BACKLOG à traiter, pas
        # une note de bas de page. Un mur de 54 noms ne se lit pas et ne se traite donc jamais.
        lignes.append(f"\n<details><summary>⚠ <b>{len(candidats)} module(s) balayé(s) "
                      f"non rattachés au registre</b> — à déclarer dans "
                      f"<code>wama/common/mecanismes.py</code>, ou à assumer comme utilitaires "
                      f"locaux (tout n'est pas un mécanisme transversal)</summary>\n")
        for dossier in dossiers_balayes:
            noms = [c.split('/')[-1] for c in candidats if c.startswith(dossier)]
            if noms:
                lignes.append(f"\n`{dossier}` ({len(noms)}) — "
                              + ' · '.join(f"`{n}`" for n in noms))
        lignes.append("\n</details>")
    if ASSUMED_LOCAL:
        lignes.append(f"\n<details><summary>Assumés utilitaires locaux : "
                      f"{len(ASSUMED_LOCAL)} (chacun avec sa raison — "
                      f"<code>ASSUMED_LOCAL</code>, wama/common/mecanismes.py)</summary>\n")
        for chemin, raison in sorted(ASSUMED_LOCAL.items()):
            lignes.append(f"- `{chemin.split('/')[-1]}` — {raison}")
        lignes.append("\n</details>")
    return '\n'.join(lignes)


def _fait_wama_data() -> str:
    """État d'avancement MESURÉ des modules de WAMA Data.

    Pourquoi ce fait existe (2026-08-22) : `PROJECT_STATUS §39` annonçait « 10 DataType » et
    « 19 fonctions » alors que le réel était 11 et 31, et ignorait deux briques entières. Un état
    écrit à la main dérive ; celui-ci est calculé depuis le code à chaque régénération.

    La colonne qui compte le plus est **Conso.** : elle sépare « livré » de « livré ET utilisé ».
    Une brique sans consommateur est inerte — l'afficher évite de confondre écrire du code et
    avancer, ce qui est arrivé au référentiel temporel (440 lignes, 0 appelant).
    """
    from wama_data.modules import measure as mesurer

    etats = mesurer()
    legende = {'✅': 'livré et consommé', '🔶': 'livré mais INERTE',
               '🔄': 'partiel', '⏳': 'non commencé'}
    compte = {}
    for e in etats:
        compte[e['etat']] = compte.get(e['etat'], 0) + 1

    externe_total = sum(e['externe'] for e in etats)
    lignes = ["> Mesuré depuis le code — **ne pas éditer à la main** (`python manage.py doc_facts`).",
              "> Registre des modules : `wama_data/modules.py`.", "",
              "**Bilan** : " + " · ".join(f"{n} {s} ({legende[s]})"
                                          for s, n in sorted(compte.items())), ""]
    if not externe_total:
        lignes += ["> 🔶 **AUCUN consommateur hors `wama_data/` — le sous-système entier est "
                   "INERTE.** Aucune app, tâche ou route ne s'en sert encore : les briques "
                   "s'appellent entre elles, et c'est tout. Le premier module à donner un usage "
                   "réel fera basculer ces lignes en ✅.", ""]
    lignes += ["| Module | Rôle | Flux | État | Briques | Testées | Conso. int/ext | Doc |",
               "|---|---|---|---|---|---|---|---|"]
    for e in etats:
        b = f"{e['briques'][0]}/{e['briques'][1]}" if e['briques'][1] else "—"
        t = str(e['testees']) if e['briques'][1] else "—"
        c = f"{e['interne']}/{e['externe']}" if e['briques'][0] else "—"
        # Une barre verticale dans une cellule casse la colonne, et un `flux` porte déjà ses
        # propres backticks : on échappe la barre et on n'en rajoute pas.
        flux = e['stream'].replace('|', '\\|')
        lignes.append(f"| **{e['name']}** | {e['role']} | {flux} | {e['etat']} | "
                      f"{b} | {t} | {c} | {e['doc'] or '—'} |")

    bloques = [e for e in etats if e['bloque_par']]
    if bloques:
        lignes.append(f"\n<details><summary>⚠ <b>{len(bloques)} module(s) avec un blocage "
                      f"déclaré</b> — ce qui empêche d'avancer, en une ligne</summary>\n")
        for e in bloques:
            lignes.append(f"- **{e['name']}** — {e['bloque_par']}")
        lignes.append("\n</details>")
    return '\n'.join(lignes)


def _fait_conformite():
    """Taille et répartition de la grille de conformité, lues dans le rapport MESURÉ.

    POURQUOI CE FAIT VIT DANS UN SKILL (2026-08-27). C'est le chiffre le plus recopié et le plus
    faux du dépôt : le skill `/conformite` a annoncé 40, puis 74, puis 77 — et le 26/08 le total
    affiché ne correspondait même plus à la somme de sa propre liste. Un skill est de la doctrine
    EXÉCUTABLE : on lui obéit, donc un chiffre périmé s'y fait suivre.

    Le bloc ne remplace pas la commande de mesure que le skill donne juste au-dessus : il donne
    l'ordre de grandeur sans exiger de l'exécuter, et il devient ROUGE dès que la grille bouge.
    """
    import json
    from collections import Counter
    from django.conf import settings

    p = Path(settings.BASE_DIR) / 'logs' / 'conformity_report.json'
    if not p.is_file():
        # Fail-safe qui le DIT. Rendre un bloc vide laisserait croire à une grille vide —
        # « une mesure faible qui se présente comme forte est pire que pas de mesure ».
        return ("- ⚠ Aucun rapport mesuré (`logs/conformity_report.json` absent) — lancer "
                "`python manage.py check_app_conformity`.")

    d = json.loads(p.read_text(encoding='utf-8'))
    criteres, apps = d.get('criteria') or {}, d.get('apps') or {}
    par_facette = Counter(v.get('facette', '?') for v in criteres.values())
    reparti = ' '.join(f"{f}:{n}" for f, n in sorted(par_facette.items()))
    jour = (d.get('generated_at') or '')[:10] or 'date inconnue'
    totaux = sorted({a.get('total') for a in apps.values() if a.get('total')})
    borne = (f"{totaux[0]} à {totaux[-1]}" if len(totaux) > 1
             else (str(totaux[0]) if totaux else '—'))
    return (
        f"- Critères de la grille : **{len(criteres)}** — {reparti} *(relevé du {jour})*\n"
        f"- Apps mesurées : **{len(apps)}** ; dénominateur par app : **{borne}** "
        f"(un critère **non applicable** sort du calcul)"
    )


def _fait_arborescence_docs():
    """L'arborescence de la doc, rendue depuis le CATALOGUE des docs (ROADMAP §25.4, palier C).

    Le README racine portait une table de 11 docs écrite à la main, quand le catalogue en déclare
    plus de 40 — et ses liens ont tous dû être recalés au déménagement du 2026-09-14. La liste vit
    dans `wama/common/docs_catalog.py` ; ce bloc n'en est que le rendu, dans l'ordre des dossiers.
    Aucune donnée lue en base : le README est versionné, il doit être le même partout.
    """
    from django.conf import settings

    from wama.common.doc_journal import MONTHS_DIR
    from wama.common.docs_catalog import DOCS, FAMILIES

    base = Path(settings.BASE_DIR)

    def _item(d):
        return f"- [{d.label}]({d.path}) — {d.description}"

    lignes = ["- **À la racine** — la doctrine, lue par tout agent et par un humain"]
    lignes += ["  " + _item(d) for d in DOCS
               if d.path and '/' not in d.path and d.path != 'README.md']
    lignes.append("- **`docs/construction/`** — la doc de CONSTRUCTION, écrite à la main : "
                  "la source des deux autres")
    for famille, libelle in FAMILIES.items():
        docs = [d for d in DOCS if d.path.startswith(f"docs/construction/{famille}/")
                and not d.path.startswith(MONTHS_DIR + '/')]
        if docs:
            lignes.append(f"  - **`{famille}/`** — {libelle}")
            lignes += ["    " + _item(d) for d in docs]
        if famille == 'suivi':
            # Une ligne pour le dossier : un mois de plus ne doit pas périmer le README.
            lignes.append(f"    - [Journal]({MONTHS_DIR}/) — Les blocs de session, un fichier par "
                          f"mois. Une trace : vrai à sa date, jamais réécrit")
    archives = sorted((base / 'docs' / 'construction' / 'archive').glob('*.md'))
    if archives:
        lignes.append(f"  - **`archive/`** — {len(archives)} documents archivés, consultables pour "
                      f"retrouver un oubli ; jamais déclarés ni réécrits")
    lignes.append("- **`docs/dev/`** — la doc DÉVELOPPEUR, GÉNÉRÉE depuis la doc de construction "
                  "et les registres : ne pas éditer")
    lignes += ["  " + _item(d) for d in DOCS if d.path.startswith('docs/dev/')]
    lignes.append("- **`docs/utilisateur/`** — la doc UTILISATEUR, générée elle aussi et filtrée par "
                  "la porte registre : n'y entre que ce qui existe")
    lignes += ["  " + _item(d) for d in DOCS if d.path.startswith('docs/utilisateur/')]
    lignes.append("- **Docs de module** — ils restent à côté de leur code")
    lignes += ["  " + _item(d) for d in DOCS
               if d.path and '/' in d.path and not d.path.startswith('docs/')]
    return '\n'.join(lignes)


def _archive_index():
    """L'index du journal : le mois où chercher un renvoi « PROJECT_STATUS §… » (`ROADMAP §25.1bis`)."""
    from django.conf import settings

    from wama.common.doc_journal import index_lines
    return '\n'.join(index_lines(Path(settings.BASE_DIR))) or '- Aucun mois au journal.'


def _open_decisions():
    """Les décisions qui attendent, lues à la ligne qui les pose : celle-là seule se referme."""
    import posixpath

    from django.conf import settings

    from wama.common.doc_journal import STATUS_PATH
    from wama.common.doc_open_items import named_in_docs
    from wama.common.docs_catalog import BY_PATH

    declared, _defects = named_in_docs(Path(settings.BASE_DIR))
    waiting = {}
    for item in declared:
        if item.is_open and item.name.startswith('decision:'):
            waiting.setdefault(item.doc, []).append(item)
    lines = []
    for path, items in waiting.items():
        link = posixpath.relpath(path, posixpath.dirname(STATUS_PATH))
        lines.append(f"- **[{BY_PATH[path].label}]({link})**")
        for item in items:
            question = re.sub(r'[*`~|\\]+', '', item.text.split(' | ')[0]).strip(' :—-.')
            question = question if len(question) <= 140 else question[:140].rsplit(' ', 1)[0] + '…'
            lines.append(f"  - `{item.name}` — {question}")
    total = sum(map(len, waiting.values()))
    return '\n'.join([f"**{total}** décision(s) en attente.", '', *lines])


def _table(header, rows):
    """Une table Markdown ; une barre dans une cellule s'échappe."""
    def line(cells):
        return '| ' + ' | '.join(str(c).replace('|', '\\|') for c in cells) + ' |'
    return '\n'.join([line(header), '|' + '---|' * len(header), *map(line, rows)])


def _real_apps():
    """Les apps du catalogue hors bac à sable : il est propre au poste, un fait qui le compte mentirait."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.sandbox import non_sandbox_apps

    return sorted(non_sandbox_apps(APP_CATALOG))


def _app_extensions():
    """Ce que chaque app accepte (« Envoyer vers », dépôt) — `app_registry.declared_extensions`."""
    from wama.common.app_registry import declared_extensions

    return _table(('App', 'Extensions'),
                  [(app, ', '.join(sorted(declared_extensions(app)))) for app in _real_apps()])


def _prompt_targets():
    """Les champs-prompt câblés — `app_metadata.PROMPT_TARGETS`."""
    from wama.common.utils.app_metadata import PROMPT_TARGETS

    def condition(target):
        when = target.get('when')
        return f"`{when['field']}` = `{when['equals']}`" if isinstance(when, dict) else f"`{when}`" if when else '—'

    rows = [(app, f"`{t['field']}`", t['kind'], condition(t), 'oui' if t.get('enrich') else 'non',
             t.get('domain') or (f"lu sur `{t['domain_field']}`" if t.get('domain_field') else '—'))
            for app, targets in sorted(PROMPT_TARGETS.items()) for t in targets]
    return _table(('App', 'Champ', 'KIND', 'Seulement si', 'Enrichi', 'Domaine'), rows)


def _enhancer_models():
    """Les modèles d'image de l'enhancer — `ENHANCER_MODELS`."""
    from wama.enhancer.utils.model_config import ENHANCER_MODELS

    return _table(('Modèle', 'Tâche', 'Échelle', 'VRAM déclarée'),
                  [(f"**{name}**", m['type'], f"{m['scale']}x", f"{m['vram_usage']} Go")
                   for name, m in ENHANCER_MODELS.items()])


def _imager_models():
    """Les modèles de l'imager — `IMAGER_MODELS`."""
    from wama.imager.utils.model_config import IMAGER_MODELS

    return _table(('Modèle', 'Produit', 'VRAM déclarée', 'Provenance'),
                  [(name, m['type'], f"{m['vram_gb']} Go", f"`{m['platform_ref']}`")
                   for name, m in sorted(IMAGER_MODELS.items(), key=lambda kv: (kv[1]['type'], kv[0]))])


# fait → (fichier de référence, fonction). Un fait vit dans UN doc (un domaine = un fichier).
# ⚠ Un skill EST un fichier de référence recevable : le chemin est relatif à BASE_DIR, rien
# d'autre n'est requis. Ouvert aux skills le 2026-08-27 — c'est là que les chiffres périmés
# coûtent le plus cher, puisqu'on leur OBÉIT au lieu de les lire.
FAITS = {
    'arborescence_docs': ('README.md', _fait_arborescence_docs),
    'outils': ('docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md', _fait_outils),
    'modeles': ('docs/construction/architecture/WAMA_MANIFEST_SPEC.md', _fait_modeles),
    'roundtrip': ('docs/construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md', _fait_roundtrip),
    'mecanismes': ('docs/construction/architecture/WAMA_MECANISMES.md', _fait_mecanismes),
    'wama_data': ('docs/construction/mondes/WAMA_DATA_WORLD.md', _fait_wama_data),
    'app_extensions': ('docs/construction/architecture/WAMA_APP_CONVENTIONS.md', _app_extensions),
    'enhancer_models': ('wama/enhancer/README.md', _enhancer_models),
    'imager_models': ('AGENTS.md', _imager_models),
    'prompt_targets': ('docs/construction/ia/WAMA_LLM.md', _prompt_targets),
    'decisions': ('docs/construction/suivi/PROJECT_STATUS.md', _open_decisions),
    'journal': ('docs/construction/suivi/PROJECT_STATUS.md', _archive_index),
    'conformite': ('.claude/skills/conformite/SKILL.md', _fait_conformite),
}

OUVRANT = "<!-- WAMA:FAITS({fid}) — généré par « python manage.py doc_facts », ne pas éditer -->"
FERMANT = "<!-- /WAMA:FAITS({fid}) -->"


class Command(BaseCommand):
    help = "Régénère les blocs de faits mesurés des .md de référence (§16.9 ①)."

    def add_arguments(self, parser):
        parser.add_argument('--check', action='store_true',
                            help="Ne rien écrire ; code sortie 1 si un bloc est périmé/absent.")
        parser.add_argument('--only', choices=sorted(FAITS),
                            help="Ne traiter que ce fait.")

    def handle(self, *args, **o):
        from django.conf import settings
        racine = Path(settings.BASE_DIR)
        perimes = []

        for fid, (fichier, calcule) in sorted(FAITS.items()):
            if o['only'] and fid != o['only']:
                continue
            chemin = racine / fichier
            # LU et RÉÉCRIT avec les fins de ligne du fichier (`newline=''` des deux côtés) :
            # `read_text` normalise en `\n` et `write_text` retraduit en `os.linesep`, si bien
            # qu'un aller-retour BASCULE la forme du fichier entier. Mesuré le 2026-09-21 :
            # régénérer un bloc de `PROJECT_STATUS.md` produisait un diff de **31 526 lignes pour
            # ZÉRO changement de contenu** (`git diff --ignore-cr-at-eol` : 0). Sur un dépôt où
            # plusieurs instances écrivent, un diff fantôme de cette taille se commite sans être
            # relu et emporte le travail des autres.
            # *Un générateur qui touche à la forme d'un fichier qu'il n'a pas écrit fabrique un
            # conflit là où il n'y avait rien à changer.*
            with chemin.open(encoding='utf-8', newline='') as f:
                texte = f.read()
            ouvrant, fermant = OUVRANT.format(fid=fid), FERMANT.format(fid=fid)
            # Le bloc peut être délimité en CRLF comme en LF : le motif accepte les deux, sinon un
            # fichier CRLF ne matche plus du tout et le contrôle annonce « marqueurs absents ».
            motif = re.compile(re.escape(ouvrant) + r"\r?\n(.*?)" + re.escape(fermant), re.S)
            m = motif.search(texte)
            if not m:
                perimes.append((fid, fichier, "marqueurs absents"))
                self.stdout.write(self.style.ERROR(
                    f"{fid}: marqueurs absents de {fichier} — poser "
                    f"« {ouvrant} » / « {fermant} » à l'endroit choisi."))
                continue

            frais = calcule().strip()
            # Comparaison sur une copie NORMALISÉE : le texte est désormais lu avec ses fins de
            # ligne réelles (pour pouvoir les réécrire à l'identique), donc un bloc CRLF ne serait
            # JAMAIS égal à un `frais` en LF — le contrôle annoncerait « périmé » à chaque passage,
            # y compris juste après une régénération. *On compare le CONTENU, on réécrit la FORME.*
            courant = m.group(1).strip().replace('\r\n', '\n')
            if courant == frais:
                self.stdout.write(self.style.SUCCESS(f"{fid}: à jour ({fichier})"))
                continue
            if o['check']:
                perimes.append((fid, fichier, "bloc périmé"))
                self.stdout.write(self.style.ERROR(f"{fid}: PÉRIMÉ ({fichier})"))
                continue
            # Le bloc RÉGÉNÉRÉ prend les fins de ligne du fichier qui l'accueille — sinon on
            # laisserait un îlot LF dans un fichier CRLF, et le prochain outil rebasculerait tout.
            # ⚠ Fin de ligne DOMINANTE, pas « il en existe une » : `PROJECT_STATUS.md` est MIXTE
            # (mesuré : 142 CRLF pour 15 763 LF). Et on NORMALISE avant de convertir — sinon le
            # `\n` d'un `\r\n` déjà posé se retraduit et produit `\r\r\n` (deux exemplaires
            # fabriqués par ma première version de ce correctif, le jour même).
            crlf = texte.count('\r\n')
            eol = '\r\n' if crlf > (texte.count('\n') - crlf) else '\n'
            fresh_block = f"{ouvrant}\n{frais}\n{fermant}".replace('\r\n', '\n')
            if eol == '\r\n':
                fresh_block = fresh_block.replace('\n', '\r\n')
            with chemin.open('w', encoding='utf-8', newline='') as f:
                f.write(motif.sub(lambda _: fresh_block, texte, count=1))
            self.stdout.write(self.style.WARNING(f"{fid}: régénéré ({fichier})"))

        # ── Docs DÉRIVÉES par plan (2026-09-11, ROADMAP §25.1 ③) ──
        # Le `.md` entier est produit par son plan (`docs_catalog.Doc.plan`, `doc_plans.build`).
        # Même contrat que les blocs : réécrit en place, `--check` refuse un fichier qui n'est
        # plus ce que son plan produit, et un plan qui ne se construit pas est CASSÉ. Passe AVANT
        # les faits en ligne, qui balaient ensuite le fichier produit comme les autres.
        if not o['only']:
            from wama.common.doc_plans import PlanError, build
            from wama.common.docs_catalog import DOCS as _DOCS
            for d in _DOCS:
                if not d.plan:
                    continue
                chemin = racine / d.path
                try:
                    frais = build(d)
                except PlanError as e:
                    perimes.append((d.key, d.path, 'plan cassé'))
                    self.stdout.write(self.style.ERROR(f"doc {d.key} ({d.path}) : CASSÉ — {e}"))
                    continue
                # Un fragment retenu par la porte n'est pas un défaut : il attend son
                # implémentation. On le dit, pour qu'il ne passe pas inaperçu.
                retenus = frais.count('<!-- WAMA:PORTE-FERMEE(')
                if retenus:
                    self.stdout.write(f"doc {d.key}: {retenus} fragment(s) retenu(s) par la porte")
                courant = (chemin.read_text(encoding='utf-8').replace('\r\n', '\n')
                           if chemin.is_file() else None)
                if courant == frais:
                    self.stdout.write(self.style.SUCCESS(f"doc {d.key}: à jour ({d.path})"))
                    continue
                if o['check']:
                    perimes.append((d.key, d.path, 'doc dérivée périmée'))
                    self.stdout.write(self.style.ERROR(f"doc {d.key}: PÉRIMÉE ({d.path})"))
                    continue
                chemin.parent.mkdir(parents=True, exist_ok=True)
                chemin.write_text(frais, encoding='utf-8')
                self.stdout.write(self.style.WARNING(f"doc {d.key}: générée ({d.path})"))

        # ── Faits EN LIGNE (2026-09-11, ROADMAP §25) : `<!-- WAMA:FAIT(reg/clé/champ) -->…` ──
        # Même contrat que les blocs : régénérés en place, `--check` refuse un fait périmé — et une
        # balise qui ne se résout pas est CASSÉE, jamais laissée pour bonne. Balayés : les docs du
        # catalogue et les skills, c'est-à-dire exactement ce que `check_docs` contrôle déjà.
        if not o['only']:
            from wama.common.docs_catalog import checked_paths
            from wama.common.fact_tags import refresh_text
            cibles = checked_paths() + sorted(
                str(p.relative_to(racine)).replace('\\', '/')
                for p in racine.glob('.claude/skills/*/SKILL.md'))
            nb_balises = 0
            for rel in cibles:
                chemin = racine / rel
                if not chemin.is_file():
                    continue
                texte = chemin.read_text(encoding='utf-8')
                if 'WAMA:FAIT(' not in texte:
                    continue
                neuf, n, erreurs = refresh_text(texte)
                nb_balises += n
                for fchemin, msg in erreurs:
                    perimes.append((fchemin, rel, 'balise cassée'))
                    self.stdout.write(self.style.ERROR(f"fait {fchemin} ({rel}) : CASSÉ — {msg}"))
                if neuf == texte:
                    continue
                if o['check']:
                    perimes.append(('en ligne', rel, 'fait périmé'))
                    self.stdout.write(self.style.ERROR(f"faits en ligne : PÉRIMÉS ({rel})"))
                    continue
                chemin.write_text(neuf, encoding='utf-8')
                self.stdout.write(self.style.WARNING(f"faits en ligne : régénérés ({rel})"))
            self.stdout.write(f"faits en ligne : {nb_balises} balise(s)")

        if perimes:
            self.stdout.write(f"\n{len(perimes)} bloc(s) à régénérer : python manage.py doc_facts")
            if o['check']:
                raise SystemExit(1)
