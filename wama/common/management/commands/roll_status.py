"""Range au journal du mois les blocs de `PROJECT_STATUS.md` antérieurs aux deux derniers jours travaillés.

    python manage.py roll_status --dry-run      ce qui partirait, sans rien écrire
    python manage.py roll_status                déplace, puis régénère l'index du point d'étape

Rejouable à toute heure, plusieurs sessions ouvertes : seuls les blocs ANCIENS bougent, et le fichier est
relu juste avant l'écriture. Rien n'est commité.
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from wama.common import doc_journal


def _read(path: Path) -> str:
    with path.open(encoding='utf-8', newline='') as handle:
        return handle.read()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as handle:
        handle.write(text)


class Command(BaseCommand):
    help = "Déplace mot pour mot les blocs anciens du point d'étape vers le journal de leur mois."

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help="Dire ce qui partirait, sans écrire.")
        parser.add_argument('--keep-days', type=int, default=doc_journal.KEPT_DAYS,
                            help="Jours gardés avant le dernier jour écrit (défaut : %(default)s).")

    def handle(self, *args, **options):
        from django.conf import settings
        base = Path(settings.BASE_DIR)
        status = base / doc_journal.STATUS_PATH
        before = _read(status)
        journals = {m: _read(base / doc_journal.month_path(m)) for m in doc_journal.months(base)}
        after, changed = doc_journal.roll(before, journals, options['keep_days'])
        for month in sorted(changed):
            added = len(doc_journal.split(changed[month])[1]) - len(
                doc_journal.split(journals.get(month, ''))[1])
            self.stdout.write(f"{doc_journal.month_path(month)} : + {added} bloc(s)")
        self.stdout.write(f"{doc_journal.STATUS_PATH} : {before.count(chr(10))} → "
                          f"{after.count(chr(10))} lignes")
        if options['dry_run'] or after == before:
            return
        if _read(status) != before:
            raise CommandError("le point d'étape vient d'être modifié par une autre session : relancer")
        for month, text in changed.items():      # le journal D'ABORD : une coupure ne perd rien
            _write(base / doc_journal.month_path(month), text)
        _write(status, after)
        from django.core.management import call_command
        call_command('doc_facts', only='journal', stdout=self.stdout)
