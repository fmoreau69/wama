"""
Prépare les démonstrations rejouées (`services/demo_replay.py`) : les cards du compte « Démo », déposées et
traitées par les outils de chaque app. Ce qui tient encore sa déclaration n'est pas refait.

    manage.py prepare_demos                         toutes
    manage.py prepare_demos --only converter.convert_image
    manage.py prepare_demos --check                 dit l'état, ne prépare rien
"""
from django.core.management.base import BaseCommand, CommandError

from wama.common.services.demo_replay import DemoNotReady, all_demos, cards_of, prepare


class Command(BaseCommand):
    help = "Prépare les cards des démonstrations rejouées (compte « Démo »)."

    def add_arguments(self, parser):
        parser.add_argument('--only', default='', help='<app>.<démonstration>, ou <app>')
        parser.add_argument('--check', action='store_true', help="Dit l'état sans rien préparer.")

    def handle(self, *args, **options):
        only, failed = options['only'], []
        demos = [d for d in all_demos() if only in ('', d.app, f'{d.app}.{d.id}')]
        if not demos:
            raise CommandError(f'aucune démonstration déclarée pour « {only} »')
        for demo in demos:
            name = f'{demo.app}.{demo.id}'
            try:
                held = len(cards_of(demo)) if options['check'] else len(prepare(demo))
            except DemoNotReady as said:
                failed.append(name)
                self.stdout.write(f'{name} : {said}')
                continue
            self.stdout.write(f'{name} : {held}/{len(demo.cards)} cards tenues, {len(demo.steps)} étapes, '
                              f'{demo.duration:.0f} s')
        if failed:
            raise CommandError(f"non préparées : {', '.join(failed)}")
