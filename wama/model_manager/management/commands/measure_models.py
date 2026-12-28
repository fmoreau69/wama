# -*- coding: utf-8 -*-
"""
Les mesures INTERNES par tâche, et l'ENTRÉE d'un modèle dans celles déjà en place
(`WAMA_QUALITE §10.13`, `common/catalog/measures.py`).

    python manage.py measure_models                       # couverture par tâche
    python manage.py measure_models --missing             # les cases (modèle, ensemble) manquantes
    python manage.py measure_models --enroll <clé> [<clé>…] --dry-run   # ce qui serait posé
    python manage.py measure_models --enroll <clé>        # le faire entrer (cards, passages de banc)
    python manage.py measure_models --enroll-missing      # tous les modèles locaux manquants
    python manage.py measure_models --enroll <clé> --remeasure   # même déjà mesuré chez un autre fournisseur

Un modèle entre dans un LOT d'évaluation par une card de plus (la configuration de référence du lot,
son modèle changé, lancée dans la file de l'app) et dans un BANC par un passage de plus sur la même
référence (file GPU, palier bas). Rien n'est recalculé pour les modèles déjà mesurés.
"""
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Couverture des mesures internes par tâche ; entrée d'un modèle dans les mesures existantes."

    def add_arguments(self, parser):
        parser.add_argument('--missing', action='store_true',
                            help="Liste les cases (modèle local installé, ensemble) non mesurées.")
        parser.add_argument('--enroll', nargs='+', metavar='MODEL_KEY', default=(),
                            help="Fait entrer ces modèles dans les ensembles de leur tâche.")
        parser.add_argument('--enroll-missing', action='store_true',
                            help="Fait entrer tous les modèles locaux qui manquent à un ensemble.")
        parser.add_argument('--dry-run', action='store_true',
                            help="Avec --enroll : dit ce qui serait posé, sans rien poser.")
        parser.add_argument('--remeasure', action='store_true',
                            help="Avec --enroll : mesure aussi un modèle déjà mesuré chez un autre "
                                 "fournisseur (sans cela il est refusé : il lit la même note).")

    def handle(self, *args, **o):
        from wama.common.catalog.measures import coverage, evaluation_sets, missing_cells
        from wama.model_manager.services.model_evaluation import enroll

        if o['remeasure'] and not o['enroll']:
            raise CommandError("--remeasure : avec --enroll et ses modèles nommés seulement")
        if o['enroll'] or o['enroll_missing']:
            keys = list(o['enroll'])
            if o['enroll_missing']:
                keys += sorted({c['model'] for c in missing_cells() if c['replayable']})
            for key in dict.fromkeys(keys):
                # Le choix explicite ne vaut que pour les modèles NOMMÉS, jamais pour un rattrapage.
                result = enroll(key, dry_run=o['dry_run'],
                                remeasure=o['remeasure'] and key in o['enroll'],
                                retry=key in o['enroll'])
                if result.get('error'):
                    self.stderr.write(f"{key} : {result['error']}")
                    continue
                self.stdout.write(self.style.SUCCESS(
                    f"{key} ({result['task'] or 'sans tâche'}) : {len(result['entered'])} entrée(s), "
                    f"{len(result['skipped'])} écartée(s)"))
                for e in result['entered']:
                    self.stdout.write(f"  + {e['label']}" + (f"  card #{e['card']}" if e.get('card') else ''))
                for s in result['skipped']:
                    self.stdout.write(f"  - {s['label']} : {s.get('reason') or s.get('error')}")
            return

        if o['missing']:
            for c in missing_cells():
                mark = '' if c['replayable'] else f"  (non rejouable : {c['reason']})"
                self.stdout.write(f"{c['model']:55s} {c['label']}{mark}")
            return

        sets = evaluation_sets()
        self.stdout.write(f"{len(sets)} ensemble(s) d'évaluation")
        for task, row in coverage().items():
            self.stdout.write(f"  {task:22s} {row['sets']:3d} ensemble(s), "
                              f"{len(row['measured']):3d} modèle(s) mesuré(s), "
                              f"{len(row['missing']):3d} installé(s) manquant(s), "
                              f"{len(row['unclocked']):3d} sans vitesse apprise")
