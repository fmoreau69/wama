# -*- coding: utf-8 -*-
"""
Scénarios nocturnes du stage `suite` — la SUITE DJANGO entre dans la grille fonctionnelle.

Demande de Fabien, 2026-09-19 : *« C'est le résultat des tests qui importe »*, après la mesure qui
a montré le trou : **2769 méthodes de test dans 149 fichiers, invisibles depuis WAMA**. Les 300
scénarios nocturnes couvrent l'UI, les sorties et la cohérence (`ui`, `output`, `consistency`,
`wired`) — aucun ne lançait la suite Django. Son verdict ne vivait que dans un terminal, et le
coût est mesuré : le 19/09, deux échecs préexistants (`AddItemToMediaLibraryTest`,
`tests_doc_plans`) ont dû être élucidés et expliqués à la main dans un handoff, alors qu'un
tableau les aurait datés et attribués.

**Un scénario par label de test**, DÉRIVÉ des apps installées qui ont au moins un fichier
`test*.py` — jamais une liste en dur : « le registre ne connaît jamais ses producteurs »
(AGENTS.md). Le verdict rejoint le même rapport JSON que les autres scénarios, donc la grille
fonctionnelle de `/apps/` l'affiche **sans une ligne de front à écrire**.

⚠⚠ LE CODE DE SORTIE DE `manage.py test` MENT — `reference_test_suite_exit_code_ment` : il sort en
**0 sans avoir rien lancé** (label inconnu, base occupée). Le verdict se lit dans la SORTIE
(`Ran N tests` + `OK` / `FAILED`), jamais dans le code retour. Aucun `Ran` = rien n'a tourné =
`SkipScenario`, pas un succès — un scénario vert qui n'a rien exécuté est pire qu'un rouge.

⭐ MESURE du 19/09, contraire a l'attente : un LABEL ERRONE n'est pas silencieux — Django
fabrique un `_FailedTest` (« Ran 1 test… FAILED (errors=1) »), donc le scenario ROUGIT et nomme le
module. C'est mieux qu'un skip : un module de test qui ne s'importe plus est un vrai defaut. Le
`SkipScenario` reste pour le cas ou RIEN n'a tourne (pas de « Ran N tests » du tout : base de test
occupee par une autre instance, erreur avant collecte).

⚠ `--keepdb` et JAMAIS `--noinput` : la base de test est PARTAGÉE avec les autres instances
(mémoire de session). `--noinput` répondrait « oui » à « détruire la base ? » — il détruirait le
travail d'à côté.
"""
from __future__ import annotations

import fnmatch
import importlib.util
import math
import re
import subprocess
import sys
from pathlib import Path

from django.conf import settings

from wama.common.services.nightly_tests import SkipScenario, register

#: Plafond d'UN lancement de `manage.py test`. Il valait pour une suite entière (« ~500 s, 1368
#: tests », 19/09) ; la suite du commun l'a dépassé chaque dimanche du 26/10 au 22/11 sans rendre
#: de verdict (`WAMA_VERIFICATION §11`). Il borne désormais une TRANCHE (`SLICE_MAX_TESTS`).
TIMEOUT_S = 2400
#: Au-delà de ce nombre de méthodes de test, une suite se joue en TRANCHES de modules, chacune
#: avec son plafond et son verdict. MESURÉ : 0,6 à 0,8 s par test (`wama.common` 3 437 tests en
#: 35 min le 12/10 ; `wama.model_manager` 1 103 tests en 902 s le 22/11) — 1 500 tests ≈ 20 min,
#: la moitié du plafond. `wama.common` en comptait 7 311 le 2026-11-28 : ~75 min d'un seul tenant,
#: c'est-à-dire jamais de verdict.
SLICE_MAX_TESTS = 1500
#: Le motif de fichier et le préfixe de méthode de la découverte de `unittest` (ceux de Django).
TEST_FILE_PATTERN = 'test*.py'
TEST_METHOD = re.compile(r'^[ \t]+(?:async[ \t]+)?def[ \t]+test\w*[ \t]*\(', re.MULTILINE)
#: Ce que Django écrit en fin de run — les deux seules formes qui valent verdict.
RAN = re.compile(r'^Ran (\d+) tests? in ([\d.]+)s', re.MULTILINE)
VERDICT_OK = re.compile(r'^OK(?: \(.*\))?$', re.MULTILINE)
VERDICT_FAILED = re.compile(r'^FAILED \((.*)\)$', re.MULTILINE)
#: Django ecrit ceci au lieu d'`OK` quand il n'a COLLECTE aucun test. Ni succes ni echec : le
#: module de test existe mais ne contient rien (mesure du 19/09 : `imager_01/tests.py` est le
#: squelette `startapp` — « Create your tests here. » — quand `composer_01` a ses tests copies).
#: Sans cette forme, le scenario tombait en « verdict ILLISIBLE », ce qui accuse a tort.
VERDICT_NO_TESTS = re.compile(r'^NO TESTS RAN$', re.MULTILINE)
#: Les rouges NOMMÉS : c'est ce qui rend la grille exploitable (quel test, pas juste combien).
NAMED = re.compile(r'^(?:FAIL|ERROR): (\S+)', re.MULTILINE)


def test_labels() -> list:
    """Labels `manage.py test` des apps installées qui ont au moins un fichier `test*.py`.

    Dérivé, jamais déclaré : une app qui gagne des tests entre d'elle-même dans la grille, et une
    app sans test n'y figure pas en vert trompeur.
    """
    from django.apps import apps as django_apps

    labels = []
    for config in django_apps.get_app_configs():
        folder = Path(config.path)
        try:
            has_tests = any(folder.glob('test*.py')) or any(folder.glob('tests/test*.py'))
        except OSError:
            continue
        # Hors périmètre : les apps TIERCES ont leurs propres suites (lancer celle de
        # `django.contrib.admin` jouerait des milliers de tests de Django).
        # ⚠ Le critère « sous BASE_DIR » ne suffit PAS : les venvs sont DANS le dépôt
        # (`venv_linux/`, `venv_win/`), donc `rest_framework` et `django.contrib.*` y passaient —
        # mesuré au premier dry-run, 22 scénarios dont 4 étrangers. C'est `site-packages` qui
        # sépare, pas la racine.
        parts = set(folder.parts)
        third_party = 'site-packages' in parts or any(p.startswith('venv_') for p in parts)
        if has_tests and not third_party:
            labels.append(config.name)
    return sorted(labels)


#: Ce que dit le détail d'un scénario qui n'a PAS rendu de verdict (délai dépassé) — la marque que
#: lisent ceux qui comptent ces mesures absentes (`nightly_tests.recent_reports`).
NO_VERDICT = 'sans rendre son verdict'


def test_modules(label: str) -> list:
    """`[(module, chemin)]` des modules de test que la découverte de Django trouve sous `label`,
    lus sur le DISQUE, sans rien importer — tri par nom.

    Mêmes règles que `unittest` (`TestLoader.discover`, celui de `DiscoverRunner`) : un fichier
    `test*.py` au nom importable, dans un dossier qui est un PAQUET (`__init__.py`) ; un dossier
    sans `__init__.py` n'est pas visité (les sources tierces de `backends/vendor/` en portent, et
    n'en ont pas). Ne rien importer est voulu : parcourir les paquets par `pkgutil` chargerait
    chaque sous-paquet du commun, moteurs compris, dans le processus de la campagne."""
    spec = importlib.util.find_spec(label)
    roots = list(getattr(spec, 'submodule_search_locations', None) or []) if spec else []
    out = []

    def walk(folder: Path, dotted: str):
        for entry in sorted(folder.iterdir()):
            if entry.is_dir():
                if entry.name.isidentifier() and (entry / '__init__.py').is_file():
                    walk(entry, f'{dotted}.{entry.name}')
            elif (entry.suffix == '.py' and entry.stem.isidentifier()
                  and fnmatch.fnmatch(entry.name, TEST_FILE_PATTERN)):
                out.append((f'{dotted}.{entry.stem}', entry))

    for root in roots:
        walk(Path(root), label)
    return sorted(out)


def count_test_methods(path: Path) -> int:
    """Méthodes `test*` d'un fichier, comptées par motif — une ESTIMATION de durée, pas un compte
    de Django (un `subTest` en boucle compte pour un). Un fichier illisible compte zéro."""
    try:
        return len(TEST_METHOD.findall(path.read_text(encoding='utf-8', errors='replace')))
    except OSError:
        return 0


def suite_slices(label: str, max_tests: int = SLICE_MAX_TESTS) -> list:
    """`[(modules, tests)]` — les tranches dans lesquelles se joue la suite de `label`.

    Une suite sous `max_tests` reste ENTIÈRE (`([label], n)`) : son lancement est celui d'avant.
    Au-delà, ses modules se coupent en tranches CONTIGUËS dans l'ordre des noms, équilibrées sur
    le nombre de méthodes. Contiguës plutôt que réparties : un module ajouté ne déplace que la
    frontière de sa tranche, et une tranche se lit d'un nom à un autre."""
    modules = [(name, count_test_methods(path)) for name, path in test_modules(label)]
    total = sum(n for _, n in modules)
    if total <= max_tests or len(modules) < 2:
        return [([label], total)]
    parts = min(len(modules), math.ceil(total / max_tests))
    slices, current, in_current, done = [], [], 0, 0
    for name, n in modules:
        current.append(name)
        in_current += n
        done += n
        if len(slices) < parts - 1 and done >= total * (len(slices) + 1) / parts:
            slices.append((current, in_current))
            current, in_current = [], 0
    if current:
        slices.append((current, in_current))
    return slices


def _run_label(label: str):
    """(ok, detail) du lancement de `manage.py test <label>` — la SORTIE fait foi."""
    return _run_labels(label, [label])


def _run_labels(name: str, labels: list):
    """(ok, detail) du lancement de `manage.py test <labels…>` — la SORTIE fait foi. `name` est
    ce que le détail nomme (le label, ou « label [i/n] » pour une tranche)."""
    def run(ctx):
        command = [sys.executable, 'manage.py', 'test', *labels, '--keepdb']
        label = name
        try:
            done = subprocess.run(command, cwd=str(settings.BASE_DIR), capture_output=True,
                                  text=True, timeout=TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return False, f"{label} : dépassé {TIMEOUT_S} s {NO_VERDICT}"
        output = f"{done.stdout}\n{done.stderr}"

        ran = RAN.search(output)
        if not ran:
            # Ni « Ran N tests » ni verdict : le runner n'a pas tourné (label vide, base occupée
            # par une autre instance, erreur d'import au chargement). JAMAIS un succès.
            tail = ' / '.join(line.strip() for line in output.strip().splitlines()[-3:])
            raise SkipScenario(f"{label} : aucun test lancé — {tail[:300]}")

        count, seconds = ran.group(1), ran.group(2)
        if VERDICT_NO_TESTS.search(output) or count == '0':
            raise SkipScenario(
                f"{label} : aucun test COLLECTE — le module existe mais ne declare rien "
                f"(squelette `startapp` ?). Ni vert ni rouge : il n'y a rien a mesurer.")
        failed = VERDICT_FAILED.search(output)
        if failed:
            names = NAMED.findall(output)
            detail = f"{label} : {count} tests en {seconds}s → FAILED ({failed.group(1)})"
            if names:
                detail += ' — ' + ', '.join(sorted(set(names))[:8])
            return False, detail
        if VERDICT_OK.search(output):
            return True, f"{label} : {count} tests en {seconds}s → OK"
        # « Ran N tests » sans verdict lisible : on ne conclut pas au vert sur un silence.
        return False, f"{label} : {count} tests lancés, verdict ILLISIBLE dans la sortie"
    return run


def register_scenarios() -> int:
    """Déclare un scénario `suite` par label, ou par TRANCHE quand la suite dépasse
    `SLICE_MAX_TESTS` (`<label>.suite.<i>`). Retourne le nombre enregistré. Une app peut déclarer
    la criticité de sa suite (`nightly_criticality` sur sa configuration, `WAMA_VERIFICATION §12.4`) ;
    sinon le planificateur la dérive."""
    from django.apps import apps
    declared = {config.name: getattr(config, 'nightly_criticality', None)
                for config in apps.get_app_configs()}
    total = 0
    for label in test_labels():
        slices = suite_slices(label)
        for index, (labels, tests) in enumerate(slices, start=1):
            if len(slices) == 1:
                scenario_id, name = f"{label}.suite", label
                description = (f"Suite Django de `{label}` — verdict lu dans la SORTIE, "
                               "jamais au code retour")
            else:
                scenario_id, name = f"{label}.suite.{index}", f"{label} [{index}/{len(slices)}]"
                description = (f"Suite Django de `{label}`, tranche {index}/{len(slices)} "
                               f"(~{tests} tests, `{labels[0].rsplit('.', 1)[-1]}` → "
                               f"`{labels[-1].rsplit('.', 1)[-1]}`) — verdict lu dans la SORTIE")
            register(
                id=scenario_id,
                app=label.split('.')[-1],
                description=description,
                stage='suite',
                run=_run_labels(name, labels),
                timeout_s=TIMEOUT_S,
                vram_gb=0.0,    # CPU pur : aucune charge GPU, donc jouable sans `--with-gpu`
                criticality=declared.get(label),
            )
            total += 1
    return total
