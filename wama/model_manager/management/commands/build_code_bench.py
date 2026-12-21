"""Construit la référence du banc du CODE (M7, `model_manager/services/code_bench.py`) : relève les
correctifs de l'historique, puis les VALIDE à blanc dans des arbres jetables — garde rouge au parent,
verte avec le vrai correctif — et écrit les tâches jouables dans `benchmarks/<banc>/reference.json`
du partage des jeux. Reprend là où un passage s'est arrêté (`logs/code_bench/validation.json`).

    manage.py build_code_bench --list                 # les candidates, sans rien jouer
    manage.py build_code_bench --limit 60             # valide au plus 60 tâches de plus, écrit la référence
"""
import json
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from wama.model_manager.services import code_bench


class Command(BaseCommand):
    help = "Relève et valide les tâches du banc du code (correctifs rejoués), écrit sa référence"

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=code_bench.HISTORY_DAYS)
        parser.add_argument('--limit', type=int, default=0,
                            help='Au plus N tâches validées de plus (0 = toutes)')
        parser.add_argument('--list', action='store_true', help='Lister les candidates, sans jouer')
        parser.add_argument('--max-lines', type=int, default=0,
                            help='Seulement les correctifs de N lignes de code changées au plus')
        parser.add_argument('--rewrite', action='store_true',
                            help="Réécrire une référence existante dont les tâches changent (sinon refus : "
                                 "des modèles rangés sur l'ancienne ne se compareraient plus)")

    def handle(self, *args, **opts):
        tasks = code_bench.candidate_tasks(days=opts['days'])
        if opts['max_lines']:
            tasks = [t for t in tasks if t['lines'] <= opts['max_lines']]
        self.stdout.write(f"{len(tasks)} correctif(s) candidat(s) sur {opts['days']} jours")
        if opts['list']:
            for t in tasks:
                self.stdout.write(f"  {t['id']} {t['date'][:10]} {t['lines']:>4} l. {t['test']} "
                                  f"<- {', '.join(t['code'])}")
            return
        log = Path(settings.BASE_DIR) / 'logs' / 'code_bench' / 'validation.json'
        log.parent.mkdir(parents=True, exist_ok=True)
        try:
            validated = json.loads(log.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            validated = {}
        todo = [t for t in tasks if t['id'] not in validated]
        if opts['limit']:
            todo = todo[:opts['limit']]
        for n, task in enumerate(todo, 1):
            result = code_bench.validate_task(task)
            validated[task['id']] = result
            code_bench._write_json(log, validated)
            verdict = 'JOUABLE' if result['playable'] else f"écartée — {result['reason']}"
            self.stdout.write(f"[{n}/{len(todo)}] {task['id']} {task['test']} : {verdict} "
                              f"({result['seconds']} s)")
        for task in [v for v in validated.values()
                     if v.get('playable') and not v.get(code_bench.SCOPE_CHECKED)]:
            validated[task['id']] = code_bench.recheck_scope(task)
            code_bench._write_json(log, validated)
            if not validated[task['id']]['playable']:
                self.stdout.write(f"{task['id']} {task['test']} : écartée à la relecture — "
                                  f"{validated[task['id']]['reason']}")
        from wama.model_manager.services.bench import benchmark_reference
        path = Path(benchmark_reference(code_bench.CODE_FIX_BENCHMARK))
        # TOUTES les tâches validées, pas seulement celles de la fenêtre du jour (revérification du
        # 2026-12-21 : reconstruite un mois plus tard, la référence perdait ses tâches anciennes sous le
        # même nom) — les plus récentes d'abord.
        kept = sorted(validated.values(), key=lambda v: v['date'], reverse=True)
        playable = [v['id'] for v in kept if v.get('playable')]
        try:
            before = [t['id'] for t in json.loads(path.read_text(encoding='utf-8')).get('tasks') or []]
        except (OSError, ValueError):
            before = None
        if before is not None and before != playable and not opts['rewrite']:
            self.stdout.write(self.style.WARNING(
                f"La référence {path} porte {len(before)} tâche(s), la validation en donne {len(playable)} : "
                f"non réécrite. Une référence qui change de tâches est un AUTRE banc (les modèles rangés "
                f"sur l'ancienne ne se comparent plus) — `--rewrite` pour la réécrire, ou un nom neuf."))
            return
        ref = code_bench.build_reference(kept, path)
        self.stdout.write(self.style.SUCCESS(
            f"{len(ref['tasks'])} tâche(s) jouable(s) sur {len(kept)} validée(s) → {path}"))
