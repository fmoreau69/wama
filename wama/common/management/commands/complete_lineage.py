"""Écrit les liens de FILIATION qui manquent aux éléments nés avant eux (`ROUTE §10.7.17`, marche ⑤).

Les anciennes écritures (`derived_from` d'une card, traces de provenance de son entrée, `source_app` d'un
asset) ne sont plus lues comme filiation : le lien (`LineageLink`) seul fait foi, et chaque geste l'écrit
avec elles. Une base d'avant le 2026-12-26 — ou restaurée d'une sauvegarde plus ancienne — se complète ici.

    python manage.py complete_lineage            # compte
    python manage.py complete_lineage --apply    # écrit ce qui manque, ne touche à rien d'autre
"""
from django.core.management.base import BaseCommand

from wama.common.services import lineage


class Command(BaseCommand):
    help = "Écrit les liens de filiation qui manquent aux éléments nés avant eux."

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true',
                            help="Écrire les liens (sans cette option : compter seulement).")

    def handle(self, *args, **options):
        done = lineage.complete(apply=options['apply'])
        self.stdout.write(f"{done['family']} famille(s), {done['input']} entrée(s), {done['asset']} asset(s) "
                          + ('reliés.' if options['apply'] else 'sans lien (écrire avec --apply).'))
