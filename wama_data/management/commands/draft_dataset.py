"""
`manage.py draft_dataset <base ou dossier>` — le manifeste `dataset` de bases connectées.

Sans `--against` : un BROUILLON (`wama_data.dataset.draft`) et les effectifs qui le jugent ; avec :
l'écart entre un manifeste existant et ces bases (`verify_lots`). Lecture seule : ni la base de
WAMA, ni les fichiers connectés ne sont écrits. Déposer le brouillon reste un geste d'utilisateur
(page des jeux de données, outil `save_my_dataset`).

    manage.py draft_dataset <dossier> --key essai-2026
    manage.py draft_dataset <dossier> --key essai-2026 --axis passation:observation:participant_id \\
                                      --axis scenario:factor
    manage.py draft_dataset <dossier> --against <manifeste.json>
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError


def _axis(text: str) -> dict:
    """`clé:rôle[:attribut des bases]`."""
    key, _, rest = text.partition(':')
    role, _, source_key = rest.partition(':')
    if not key or not role:
        raise CommandError(f"--axis « {text} » : attendu clé:rôle[:attribut]")
    return {'key': key, 'role': role, **({'source_key': source_key} if source_key else {})}


class Command(BaseCommand):
    help = "Propose le manifeste de bases connectées, ou les confronte à un manifeste existant."

    def add_arguments(self, parser):
        parser.add_argument('path')
        parser.add_argument('--key', default='brouillon')
        parser.add_argument('--name', default='')
        parser.add_argument('--axis', action='append', default=[], metavar='CLE:ROLE[:ATTRIBUT]')
        parser.add_argument('--against', default='', metavar='MANIFESTE.json')

    def handle(self, *args, **options):
        from wama.common.manifests.ingest import validate
        from wama_data.dataset import draft, verify_lots
        from wama_data.functions.io.connector import connect
        try:
            lots = connect(options['path'])
            if options['against']:
                manifest = json.loads(Path(options['against']).read_text(encoding='utf-8'))
                self.stdout.write(verify_lots(manifest.get('body') or {}, lots).render())
                return
            proposal = draft(lots, options['key'], options['name'],
                             [_axis(a) for a in options['axis']])
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc))
        self.stdout.write(json.dumps(proposal.manifest, ensure_ascii=False, indent=2))
        report = self.stderr.write
        report(f"{len(lots)} base(s) connectée(s)")
        for attribute, counts in sorted(proposal.attributes.items()):
            shown = ', '.join(f'{v} ({n})' for v, n in sorted(counts.items())[:6])
            report(f"  {attribute} : {len(counts)} valeur(s) — {shown}")
        for stream, count in proposal.partial_streams.items():
            report(f"  flux « {stream} » : {count} base(s) sur {len(lots)}")
        for error in validate(proposal.manifest):
            report(f"  à compléter : {error}")
