#!/usr/bin/env python3
"""
Rôle « librarian » — projet GitHub / paquet Python → manifeste `library` (SPEC §7.4-4).

Pilote BORNÉ (leçons wama-dev-ai : tâche étroite, one-shot, jamais d'auto-application) :
  1. rassemble les SOURCES (README + pyproject d'un dépôt GitHub, ou métadonnées du
     paquet installé) ;
  2. un seul appel LLM (Ollama local, ou `--provider albert`), avec le corpus
     `manifests/libraries/` en exemple ;
  3. la sortie est validée MÉCANIQUEMENT (`ingest.validate`) et, si la lib est installée,
     diffée contre la vérité terrain (`extract_library`) ;
  4. écrit dans `outputs/` avec PENDING_HUMAN_VALIDATION — n'ingère JAMAIS en base.

Usage (depuis la racine du repo, venv_linux) :
    python wama-dev-ai/run_librarian.py --dist faster-whisper           # offline (installé)
    python wama-dev-ai/run_librarian.py --dist gguf                     # publié sur PyPI, pas installé
    python wama-dev-ai/run_librarian.py --repo SYSTRAN/faster-whisper   # depuis GitHub
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django
django.setup()

# Helpers COMMUNS aux rôles (extraits d'ici le 2026-08-27 à la naissance de scout/integrator).
from role_utils import (  # noqa: E402
    PACKAGING_FILES, add_llm_arguments, call_llm, complete_library_envelope,
    enforce_install_channel, enforce_published_facts, extract_json,
    fetch as _fetch, github_head_sha, local_llm_guard, pypi_metadata, pypi_published,
    repo_requirements, requirements_verdict, resolve_model, unread_distribution_reason)

PROMPT = (Path(__file__).parent / 'prompts' / 'librarian.txt').read_text(encoding='utf-8')
EXEMPLES_DIR = REPO_ROOT / 'manifests' / 'libraries'
OUTPUTS = Path(__file__).parent / 'outputs'
MAX_SOURCE_CHARS = 20000   # tâche étroite : on tronque plutôt que de faire dériver


def sources_repo(repo, branch_asked=''):
    """README + pyproject/setup d'un dépôt GitHub (branche par défaut main puis master, ou celle
    DEMANDÉE — la branche qu'une dépendance `git+…@<branche>` désigne, 2026-11-13).

    Rend aussi les FAITS dont le canal d'installation dépend : la branche lue et les fichiers
    de paquet trouvés (`enforce_install_channel`)."""
    parts, packaging, found_branch = [], [], None
    for branch in ((branch_asked,) if branch_asked else ('main', 'master')):
        # Métadonnées d'ABORD, README en DERNIER : c'est lui qui déborde du budget de
        # troncature, pas l'inverse (vécu : requirements/LICENSE n'atteignaient pas le prompt).
        for fname in ('pyproject.toml', 'setup.py', 'setup.cfg', 'requirements.txt',
                      'LICENSE', 'LICENSE.txt', 'README.md'):
            try:
                txt = _fetch(f'https://raw.githubusercontent.com/{repo}/{branch}/{fname}')
                parts.append(f'===== {fname} ({branch}) =====\n{txt}')
                if fname in PACKAGING_FILES:
                    packaging.append(fname)
            except Exception:
                continue
        if parts:
            found_branch = branch
            break
    if not parts:
        raise SystemExit(f"Aucune source récupérable pour {repo} (réseau/proxy ?).")
    return f'https://github.com/{repo}', '\n\n'.join(parts), found_branch, packaging


def sources_dist(dist_name, version=''):
    """Métadonnées du paquet INSTALLÉ, présentées comme matériau brut (pas pré-mâché) — sinon
    celles qu'il PUBLIE sur PyPI (`role_utils.pypi_metadata`, 2026-11-06). Rend aussi `(nom,
    version)` publiés dans ce second cas : le canal pip se pose d'après eux, pas d'après le LLM.
    `version` (2026-12-24) : celle qu'une autre librairie requiert (`settle_brought_first`) — lue
    sur PyPI à cette version quand l'installée est une autre ou manque."""
    import importlib.metadata as im
    try:
        d = im.distribution(dist_name)
        if version and d.version != version:
            raise im.PackageNotFoundError(dist_name)
    except im.PackageNotFoundError:
        published = pypi_metadata(dist_name, version=version)
        if published is None:
            raise SystemExit(unread_distribution_reason(dist_name))
        return f"pypi:{published['name']}=={published['version']}", published['text'], published
    # PAS str(d.metadata) : le repli d'en-têtes email lève HeaderParseError sur les
    # valeurs longues. On sérialise les items nous-mêmes (+ le README en payload).
    meta = '\n'.join(f'{k}: {str(v)[:500]}' for k, v in d.metadata.items())
    try:
        payload = d.metadata.get_payload()
        if payload:
            meta += f'\n\n===== README (payload) =====\n{payload[:6000]}'
    except Exception:
        pass
    eps = '\n'.join(f'{ep.group}: {ep.name} = {ep.value}' for ep in d.entry_points)
    deps = '\n'.join(d.requires or [])
    return (f'importlib.metadata:{d.name}=={d.version}',
            f'===== PKG-INFO =====\n{meta}\n\n===== entry_points =====\n{eps}'
            f'\n\n===== requires =====\n{deps}', None)


def propose_apart(dist, version):
    """`--apart` : la version d'une librairie DÉJÀ au corpus, dans un environnement à part — l'existant le
    plus proche de ses exigences s'il l'accueille, essai compris, un neuf en dernier recours —, mesurée
    et proposée sans modèle de langage : tout y est un fait (`library.apart_manifests`). Les
    propositions d'une pile mesurée AVANT que celle-ci ne porte plus se retirent de la file."""
    from wama.common.manifests.builtin.library import apart_manifests
    from wama.common.manifests.ingest import validate
    from wama.common.manifests.proposals import judge
    manifests, notes = apart_manifests(f'{dist}=={version}')
    for note in notes:
        print(f'[librarian] canal : {note}')
    if not manifests:
        raise SystemExit(f"{dist} {version} : aucun environnement à part ne se propose — "
                         + ' ; '.join(notes))
    # « Valider » refuserait l'un d'eux : rien ne se dépose, la route s'arrête en disant pourquoi au lieu
    # d'attendre une validation impossible.
    refused = [f"{item['key']} : {error}" for item in manifests for error in judge(item)]
    if refused:
        raise SystemExit(f"{dist} {version} : pile refusée — " + ' ; '.join(refused))
    manifest, companions = manifests[0], manifests[1:]
    OUTPUTS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime('%Y-%m-%d_%H-%M')
    output = OUTPUTS / f"library_{manifest['key'].replace('/', '_')}_{stamp}.json"
    output.write_text(json.dumps({
        'status': 'PENDING_HUMAN_VALIDATION', 'role': 'librarian', 'provider': '', 'model': '',
        'provenance': f'pypi:{dist}=={version}', 'validation_errors': list(validate(manifest) or []),
        'install_channel_notes': notes, 'manifest': manifest, 'companions': companions,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    origin = str(output.relative_to(REPO_ROOT))
    print(f'[librarian] → {origin}')
    deposit(manifests, origin)


def deposit(manifests, origin):
    """Dépose la librairie et sa pile (`proposals.propose_stack`), et le dit."""
    from wama.common.manifests.proposals import propose_stack
    proposed, dropped = propose_stack(manifests, origin)
    for obj in proposed:
        print(f'[librarian] proposition en attente de validation : {obj.manifest_kind}:{obj.key}'
              + (f' ({len(obj.errors)} erreur(s))' if obj.errors else ''))
    if dropped:
        print(f"[librarian] retirées de la file, la pile mesurée ne les porte plus : {', '.join(dropped)}")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--repo', help='Dépôt GitHub owner/name')
    g.add_argument('--dist', help='Distribution Python installée, sinon publiée sur PyPI')
    ap.add_argument('--branch', default='',
                    help="--repo : la branche à lire (celle qu'une dépendance git désigne) ; "
                         "défaut main puis master — sa tête est mesurée en commit")
    ap.add_argument('--version', default='',
                    help="--dist : la version à déclarer (celle qu'une autre librairie requiert, "
                         "dite par sa proposition) ; défaut : l'installée, sinon la dernière publiée")
    ap.add_argument('--apart', action='store_true',
                    help="--dist et --version : déclarer cette version dans un environnement À PART — "
                         "l'existant le plus proche de ses exigences, essayé, sinon un neuf —, sans "
                         "toucher à celles qu'elle déclare ailleurs")
    add_llm_arguments(ap, role='dev')
    args = ap.parse_args()
    if args.apart:
        if not (args.dist and args.version):
            ap.error('--apart demande --dist et --version')
        return propose_apart(args.dist, args.version)

    branch, packaging, published_facts = None, [], None
    if args.repo:
        provenance, matiere, branch, packaging = sources_repo(args.repo, args.branch)
    else:
        provenance, matiere, published_facts = sources_dist(args.dist, args.version)
    matiere = matiere[:MAX_SOURCE_CHARS]

    exemples = '\n\n'.join(f.read_text(encoding='utf-8')
                           for f in sorted(EXEMPLES_DIR.glob('*.json'))[:2])
    model = resolve_model(args.provider, 'dev', args.model)
    print(f'[librarian] {args.provider} / {model} | provenance : {provenance}')
    keep_alive = local_llm_guard(args.provider, model, force=args.force, wait_max=args.wait_max,
                                 log=lambda m: print(f'[librarian] {m}'))

    # Le vocabulaire FERMÉ de `identity.role`, lu de sa déclaration (2026-12-24 : sans lui, le LLM
    # inventait `qa`, `conversion`, `tool` — trois propositions invalides de suite).
    from wama.common.manifests.builtin.library import LIBRARY_ROLES
    roles = ', '.join(f'{key} ({label})' for key, label in LIBRARY_ROLES.items())
    user_msg = (f'EXEMPLE(S) de manifeste `library` valide :\n{exemples}\n\n'
                f'`body.identity.role` : une de ces valeurs exactement, ou null — {roles}.\n\n'
                f'SOURCES du projet à traduire :\n{matiere}\n\n'
                f'Produis le manifeste `library` de ce projet (JSON seul).')
    reponse = call_llm(args.provider, model, PROMPT, user_msg, keep_alive=keep_alive)
    manifest = extract_json(reponse)

    # ── Contrôles MÉCANIQUES (le LLM propose, la chaîne d'ingest juge) ──────────
    # Le CANAL d'installation se pose d'après les faits du dépôt (paquet ou non, tête mesurée).
    notes, deps_verdict = [], None
    identity = ((manifest.get('body') or {}).get('identity') or {})
    if identity.get('role') and identity['role'] not in LIBRARY_ROLES:
        # Un rôle hors du vocabulaire n'est pas une source prouvée (règle 4 du prompt) : null, dit.
        notes.append(f"identity.role {identity['role']!r} hors vocabulaire → null (à poser en "
                     "validant)")
        identity['role'] = None
    if published_facts:
        manifest = enforce_published_facts(manifest, published_facts, notes)
    if args.repo:
        sha, published = None, False
        if packaging:
            pip = ((manifest.get('body') or {}).get('install') or {}).get('pip') or ''
            name = re.split(r'[=<>~!\[; ]', pip, maxsplit=1)[0].strip()
            pinned = pip.split('==', 1)[1].strip() if '==' in pip else ''
            published = pypi_published(name, pinned)
        if not (packaging and published is not False):
            try:
                sha = github_head_sha(args.repo, branch)
            except Exception as exc:
                notes.append(f"tête de {args.repo}@{branch} non mesurée : {exc}")
        manifest = enforce_install_channel(manifest, args.repo, packaging, sha, notes,
                                           published=published)
        manifest = complete_library_envelope(manifest, args.repo, notes)
        # Dépendances du code, lues AU COMMIT mesuré, confrontées au venv de référence.
        files = {}
        for fname in ('requirements.txt', 'pyproject.toml'):
            try:
                files[fname] = _fetch(
                    f'https://raw.githubusercontent.com/{args.repo}/{sha or branch}/{fname}')
            except Exception:
                continue
        deps_verdict = requirements_verdict(repo_requirements(files))
        # Une dépendance tirée d'un DÉPÔT GitHub est sa propre librairie vendorisée, REQUISE par
        # celle-ci (2026-11-13) : le `requires` la nomme — il reste pendant, donc la validation le
        # dit, tant que son manifeste n'est pas proposé à son tour (`--repo <son dépôt>`).
        for dep in deps_verdict['vendor']:
            if not dep['repo']:
                notes.append(f"dépendance {dep['requirement']!r} hors GitHub : la voie vendor ne "
                             "l'accepte pas — à résoudre à la main")
                continue
            requires = manifest.setdefault('requires', [])
            ref = {'kind': 'library', 'key': dep['key']}
            if ref not in requires:
                requires.append(ref)
            notes.append(f"dépendance git {dep['requirement']!r} → librairie vendorisée requise "
                         f"« {dep['key']} » : run_librarian --repo {dep['repo']}"
                         + (f" --branch {dep['ref']}" if dep['ref'] else '')
                         + " (sa tête est mesurée en commit)")
        if any(deps_verdict[k] for k in ('conflicts', 'pinned', 'missing')):
            notes.append(f"dépendances vs venv de référence : {len(deps_verdict['conflicts'])} "
                         f"conflit(s) de borne, {len(deps_verdict['pinned'])} épingle(s) d'amont, "
                         f"{len(deps_verdict['missing'])} manquante(s)"
                         + (' — ' + ', '.join(f"{c['requirement']} (venv {c['installed']})"
                                              for c in deps_verdict['conflicts'][:4])
                            if deps_verdict['conflicts'] else ''))
    # Les CONTRAINTES d'installation se CALCULENT par simulation (2026-12-02), elles ne se devinent
    # pas : `requirements_verdict` range « satisfaite » une exigence comme `torch>=2.1` sans suivre
    # les épingles de torch — le manifeste d'`inworld-voice-isolation` est sorti `constraints: {}`,
    # et son installation a ramené `nvidia-nccl-cu12` de 2.30.4 à 2.27.5 sous les services en
    # marche. La même simulation que l'installeur jouera (`pip --dry-run`) dit ce qui bougerait ;
    # `no_deps` ou les versions figées se posent ici, mécaniquement, pour le canal pip.
    simulation = None
    companions, unmeasured = [], ''
    pip_spec = ((manifest.get('body') or {}).get('install') or {}).get('pip') or ''
    if pip_spec:
        from wama.common.manifests.builtin.library import (companion_manifests,
                                                           write_settled_install)
        from wama.model_manager.services.model_installer import settle_library_constraints
        settled = settle_library_constraints(pip_spec)
        simulation = settled.get('simulation')
        unmeasured = settled['note'] if settled.get('undone') else ''
        if settled.get('note'):
            notes.append(settled['note'])
        write_settled_install(manifest, settled)
        # La PILE d'un environnement neuf (2026-12-07) : chaque autre librairie qui y change de
        # version est proposée À CÔTÉ, déclarée dans cet environnement — jamais une contrainte.
        companions, companion_notes = companion_manifests(settled)
        notes.extend(companion_notes)

    from wama.common.manifests.ingest import validate
    erreurs = list(validate(manifest) or [])

    divergences = {}
    cle = manifest.get('key') or ''
    try:
        from wama.common.manifests.builtin.library import extract_library
        verite = extract_library(cle)
    except Exception:
        verite = None
    if verite:
        for chemin in (('body', 'identity', 'version'), ('body', 'identity', 'license'),
                       ('body', 'identity', 'repository'), ('body', 'install', 'pip')):
            a, b = manifest, verite
            for k in chemin:
                a = (a or {}).get(k)
                b = (b or {}).get(k)
            if (a or None) != (b or None):
                divergences['.'.join(chemin)] = {'llm': a, 'mecanique': b}

    OUTPUTS.mkdir(exist_ok=True)
    horodatage = datetime.now().strftime('%Y-%m-%d_%H-%M')
    sortie = OUTPUTS / f'library_{(cle or "inconnu").replace("/", "_")}_{horodatage}.json'
    sortie.write_text(json.dumps({
        'status': 'PENDING_HUMAN_VALIDATION',
        'role': 'librarian',
        'provider': args.provider,
        'model': model,
        'provenance': provenance,
        'validation_errors': erreurs,
        'divergences_vs_mecanique': divergences,
        'install_channel_notes': notes,
        'requirements_verdict': deps_verdict,
        'install_simulation': simulation,
        'manifest': manifest,
        'companions': companions,
    }, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f'[librarian] → {sortie.relative_to(REPO_ROOT)}')
    for note in notes:
        print(f'[librarian] canal : {note}')
    # La proposition entre au MAGASIN, en bac à sable, comme celle du rôle `model` (2026-10-01) :
    # c'est là que le geste « Valider » du model manager la trouve. Sans ce dépôt, un manifeste
    # de librairie ne pouvait entrer au corpus que par un terminal.
    if unmeasured:
        # Un manifeste sans sa mesure remplacerait celui qui attend, et retirerait sa pile de la file.
        raise SystemExit(f'[librarian] rien n\'est déposé — {unmeasured}')
    if cle:
        deposit([manifest, *companions], str(sortie.relative_to(REPO_ROOT)))
    print(f'[librarian] validation : {len(erreurs)} erreur(s)'
          + (f' — {erreurs[:3]}' if erreurs else ' — manifeste VALIDE'))
    if verite:
        print(f'[librarian] divergences vs extraction mécanique : {len(divergences)}'
              + (f' — {list(divergences)[:4]}' if divergences else ' — accord total'))
    else:
        print('[librarian] pas de vérité terrain (lib non installée) — validation humaine seule')


if __name__ == '__main__':
    main()
