"""Réunir le concile de WAMA depuis une session de développement, et lire son verdict.

Le concile est la brique de l'assistant (`assistant_engine._delegate_wave`, celle que l'outil
`delegate` et la commande `/concile` emploient) : la même question à plusieurs agents de
compétences différentes (`assistant_skills.DOMAINES`), sur des modèles distants différents, puis
une conclusion (`decide`). Ce script ne fait que l'APPELER, en lecture seule, pour le compte
donné — il n'écrit rien en base, ne lance aucune tâche.

    # lancer (sous WSL, depuis la racine du dépôt — à mettre en tâche de fond : plusieurs minutes)
    venv_linux/bin/python .claude/skills/concile/run_council.py run --user <login> \
        --dossier <dossier.md> --out <sortie.json> --hats
    venv_linux/bin/python .claude/skills/concile/run_council.py run --user <login> \
        --dossier <dossier.md> --out <sortie.json> --agents dev,critique,methodology --decide review

    # lire : un avis par agent (son modèle, son option), le classement croisé démasqué, la décision
    venv_linux/bin/python .claude/skills/concile/run_council.py read <sortie.json>

`read` n'a pas besoin de Django : il marche aussi côté Windows.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

#: Les six chapeaux de De Bono tels que le moteur les compose (`assistant_engine`, description de
#: l'outil `delegate`) : le NOIR est `critique`, le BLEU est le décideur (`synthesis`).
HATS = ('facts', 'intuition', 'benefits', 'critique', 'ideas')


def _django():
    sys.path.insert(0, str(ROOT))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
    import django
    django.setup()


def run(args) -> None:
    _django()
    from django.contrib.auth import get_user_model
    from wama.common.services import assistant_engine as ae

    dossier = Path(args.dossier).read_text(encoding='utf-8').strip()
    if args.hats:
        agents, decide = list(HATS), 'synthesis'
    else:
        agents = [a.strip() for a in args.agents.split(',') if a.strip()]
        decide = args.decide
    options = [o.strip() for o in (args.options or '').split('|') if o.strip()]
    user = get_user_model().objects.get(username=args.user)
    provider, llm_model = ae.resolve_turn_model(user)
    print('modèle du tour :', provider, llm_model, '· agents :', agents, '· décision :', decide,
          flush=True)
    # Les couloirs que le moteur va tirer, DITS avant de lancer (2026-12-07 : un concile lancé
    # sous un compte « 100 % local » a tourné sur un seul petit modèle sans que rien ne le montre).
    # L'arbitre RÉSERVÉ avant les couloirs, comme le fait la vague (`_reserved_arbiter`, 2026-12-20).
    reserved = ae._reserved_arbiter(user, decide)
    lanes = ae._sub_agent_lanes(user, provider, llm_model, len(agents), council=True, decider=reserved)
    exclude = {ae.turn_model_key(*lane) for lane in lanes}
    print('couloirs :', [ae.turn_model_key(*lane) for lane in lanes],
          '· arbitre :', ae._decider_lane(user, provider, llm_model, exclude, decider=reserved), flush=True)
    started = time.monotonic()
    payload = {'task': dossier, 'agents': agents, 'decide': decide}
    if options:
        payload['options'] = options
    result, trace, usage = ae._delegate_wave(
        user, payload, provider=provider, llm_model=llm_model, depth=0,
        deadline=time.monotonic() + args.deadline, budget=ae.MAX_DELEGATIONS_PER_TURN)
    print('durée', round(time.monotonic() - started), 's', flush=True)
    out = {'agents': agents, 'decide': decide, 'result': result, 'usage': usage,
           'trace': [{k: v for k, v in t.items() if k != 'steps'}
                     | {'tools': [s.get('tool') for s in t.get('steps') or ()]} for t in trace]}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str),
                              encoding='utf-8')
    print('écrit', args.out)


def _answer(report: dict, dossier: str) -> str:
    """Le texte de l'avis sans le dossier, que certains agents recopient en tête."""
    text = report.get('report') or report.get('response') or report.get('error') or ''
    if dossier and text.startswith(dossier[:200]):
        text = text[len(dossier):]
    return text.strip()


def read(args) -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    data = json.loads(Path(args.out).read_text(encoding='utf-8'))
    result = data.get('result') or {}
    reports = result.get('reports') or []
    trace = data.get('trace') or []
    agents = data.get('agents') or []
    dossier = reports[0].get('task', '') if reports else ''
    print(f"## {len(reports)} agents · décision « {data.get('decide')} »")
    for i, report in enumerate(reports):
        domain = agents[i] if i < len(agents) else '?'
        model = report.get('model') or (trace[i].get('model') if i < len(trace) else '')
        state = 'ÉCHEC' if 'error' in report else 'avis'
        print(f"\n### [{i}] {domain} — {model or '(modèle inconnu)'} — {state}")
        if i < len(trace) and trace[i].get('replaced'):
            # Un agent en panne est remplacé une fois (`_replacement_lane`) : le modèle affiché
            # est le REMPLAÇANT, pas le couloir annoncé avant le lancement.
            print(f"⚠ remplaçant : le couloir annoncé a échoué — {trace[i]['replaced'][:200]}")
        print(_answer(report, dossier)[:args.width])
    reviewers = [t for t in trace if t.get('role') == 'reviewer']
    if reviewers:
        # Les lettres du classement sont des AVIS ANONYMES et MÉLANGÉS (`_anonymise`), pas les
        # options du dossier : chaque relecteur porte sa propre lettre (`own`).
        letter_of = {t.get('own'): t.get('model') for t in reviewers}
        print('\n## Relecture croisée (lettre → modèle de l\'avis)')
        for t in reviewers:
            print(f"- {t.get('model')} (avis {t.get('own')}) classe : {t.get('ranking')}")
        for row in (result.get('decision') or {}).get('ranking') or ():
            print(f"  · {row['letter']} = {letter_of.get(row['letter'], '?')} : rang moyen "
                  f"{row['average_rank']} ({row['rankings']} classements)")
    decision = result.get('decision') or {}
    deciders = [t for t in trace if t.get('role') == 'decider']
    print('\n## Décision' + (f" — {deciders[-1].get('model')}" if deciders else ''))
    if len(deciders) > 1:
        # L'arbitre en échec est remplacé une fois : le DERNIER décideur est celui qui a conclu.
        print(f"⚠ arbitres tentés : {[d.get('model') for d in deciders]}")
    if any(d.get('tools') for d in deciders):
        print(f"⚠ le décideur a appelé des outils : {[d.get('tools') for d in deciders]}")
    print(json.dumps({k: v for k, v in decision.items() if k != 'ranking'},
                     ensure_ascii=False, indent=1)[:args.width])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    p_run = sub.add_parser('run')
    p_run.add_argument('--user', required=True, help='compte pour lequel le concile tourne')
    p_run.add_argument('--dossier', required=True, help='fichier texte : question + faits + options')
    p_run.add_argument('--out', required=True)
    p_run.add_argument('--hats', action='store_true', help='les six chapeaux de De Bono')
    p_run.add_argument('--agents', default='dev,critique,methodology',
                       help='domaines de `assistant_skills.DOMAINES`, séparés par des virgules')
    p_run.add_argument('--decide', default='review', choices=('review', 'synthesis', 'vote'))
    p_run.add_argument('--options', default='', help='pour un vote : options séparées par |')
    p_run.add_argument('--deadline', type=int, default=1500, help='secondes')
    p_read = sub.add_parser('read')
    p_read.add_argument('out')
    p_read.add_argument('--width', type=int, default=6000, help='caractères par avis')
    args = parser.parse_args()
    (run if args.command == 'run' else read)(args)


if __name__ == '__main__':
    main()
