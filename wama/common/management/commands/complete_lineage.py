"""Écrit les liens de FILIATION qui manquent aux éléments nés avant eux (`ROUTE §10.7.17`, marche ⑤).

Les anciennes écritures (`derived_from` d'une card, traces de provenance de son entrée, `source_app` d'un
asset) ne sont plus lues comme filiation : le lien (`LineageLink`) seul fait foi, et chaque geste l'écrit
avec elles. Une base d'avant le 2026-12-26 — ou restaurée d'une sauvegarde plus ancienne — se complète ici.

    python manage.py complete_lineage            # compte
    python manage.py complete_lineage --apply    # écrit ce qui manque, ne touche à rien d'autre

Et l'inverse — les traces de provenance des cards RETIRÉES avant le 2026-12-26, que plus rien ne lit
(`provenance.removed_cards_traces`) :

    python manage.py complete_lineage --removed-cards                    # compte, par compte et par app
    python manage.py complete_lineage --removed-cards --apply --backup <fichier>   # copie, puis efface
"""
from django.core.management.base import BaseCommand, CommandError

from wama.common.services import lineage


class Command(BaseCommand):
    help = "Écrit les liens de filiation qui manquent aux éléments nés avant eux."

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true',
                            help="Écrire les liens (sans cette option : compter seulement).")

        parser.add_argument('--removed-cards', action='store_true',
                            help="Traces de provenance des cards retirées : compter, ou effacer (--apply).")
        parser.add_argument('--backup', default='',
                            help="Fichier où copier les traces avant de les effacer (exigé avec --apply).")

    def handle(self, *args, **options):
        if options['removed_cards']:
            return self.removed_cards(options['apply'], options['backup'])
        done = lineage.complete(apply=options['apply'])
        self.stdout.write(f"{done['family']} famille(s), {done['input']} entrée(s), {done['asset']} asset(s) "
                          + ('reliés.' if options['apply'] else 'sans lien (écrire avec --apply).'))

    def removed_cards(self, apply, backup):
        from django.db.models import Count

        from wama.common.models import InputProvenance
        from wama.common.utils.provenance import forget_removed_cards, removed_cards_traces
        rows = removed_cards_traces()
        total, before = rows.count(), InputProvenance.objects.count()
        self.stdout.write(f'{total} trace(s) de cards retirées, sur {before}.')
        for field in ('app', 'user_id', 'kind'):
            self.stdout.write(f'  {field} : ' + ', '.join(
                f"{r[field]} {r['n']}" for r in rows.order_by().values(field).annotate(n=Count('pk'))
                .order_by('-n')[:12]))
        if not apply:
            self.stdout.write('Rien effacé (--apply --backup <fichier> pour le faire).')
            return
        if not backup:
            raise CommandError('--backup <fichier> : les traces sont copiées avant de partir.')
        try:
            gone = forget_removed_cards(backup)
        except (ValueError, OSError) as refusal:
            raise CommandError(str(refusal))
        self.stdout.write(f'{gone} effacée(s), copie : {backup} ; restent {InputProvenance.objects.count()}.')
