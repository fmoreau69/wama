"""
`manage.py draft_dataset <base ou dossier>` — le manifeste `dataset` de bases connectées.

Sans `--against` : un BROUILLON (`wama_data.dataset.draft`) et les effectifs qui le jugent ; avec :
l'écart entre un manifeste existant et ces bases (`verify_lots`). Lecture seule : ni la base de
WAMA, ni les fichiers connectés ne sont écrits. Déposer le brouillon reste un geste d'utilisateur
(page des jeux de données, outil `save_my_dataset`).

    manage.py draft_dataset <dossier> --key essai-2026
    manage.py draft_dataset <dossier> --key essai-2026 --axis passation:observation:participant_id \\
                                      --axis scenario:factor:crosses=passation
    manage.py draft_dataset <dossier> --key essai-2026 --nature centrale:ecg=cardiac
    manage.py draft_dataset <dossier> --against <manifeste.json>
    manage.py draft_dataset <dossier> --against <manifeste.json> --containing cardiac
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError


def _axis(text: str) -> dict:
    """`clé:rôle[:attribut des bases][:relation=axe]`. Les relations sont celles du manifeste
    (`contains`, `crosses`, `attached_to`) : c'est le kind qui les valide."""
    key, _, rest = text.partition(':')
    role, *others = rest.split(':')
    if not key or not role:
        raise CommandError(f"--axis « {text} » : attendu clé:rôle[:attribut][:relation=axe]")
    axis = {'key': key, 'role': role}
    for part in filter(None, others):
        relation, given, target = part.partition('=')
        axis.update({relation: target} if given else {'source_key': part})
    return axis


def _natures(texts) -> dict:
    """`flux=nature` (tout le flux) ou `flux:colonne=nature` (répétable), à la forme du manifeste."""
    found = {}
    for text in texts:
        place, _, nature = text.rpartition('=')
        stream, _, column = place.partition(':')
        if not stream or not nature:
            raise CommandError(f"--nature « {text} » : attendu flux[:colonne]=nature")
        if not column:
            found[stream] = nature
        elif isinstance(found.setdefault(stream, {}), dict):
            found[stream][column] = nature
        else:
            raise CommandError(f"--nature « {text} » : « {stream} » a déjà une nature pour tout le flux")
    return found


class Command(BaseCommand):
    help = "Propose le manifeste de bases connectées, ou les confronte à un manifeste existant."

    def add_arguments(self, parser):
        parser.add_argument('path')
        parser.add_argument('--key', default='brouillon')
        parser.add_argument('--name', default='')
        parser.add_argument('--axis', action='append', default=[], metavar='CLE:ROLE[:ATTRIBUT][:RELATION=AXE]')
        parser.add_argument('--nature', action='append', default=[], metavar='FLUX[:COLONNE]=NATURE')
        parser.add_argument('--containing', default='', metavar='NATURE',
                            help="Avec --against : les bases qui contiennent un signal de cette nature.")
        parser.add_argument('--against', default='', metavar='MANIFESTE.json')

    def handle(self, *args, **options):
        from wama.common.manifests.ingest import validate
        from wama.common.manifests.builtin.dataset import SIGNAL_NATURES
        from wama_data.dataset import draft, lots_with, verify_lots
        from wama_data.functions.io.connector import connect
        if options['containing'] and not options['against']:
            raise CommandError("--containing lit les natures d'un manifeste : donner --against")
        if options['containing'] and options['containing'] not in SIGNAL_NATURES:
            raise CommandError(f"--containing : nature inconnue (attendu : {', '.join(SIGNAL_NATURES)})")
        try:
            lots = connect(options['path'])
            if options['against']:
                manifest = json.loads(Path(options['against']).read_text(encoding='utf-8'))
                if options['containing']:
                    found = lots_with(manifest.get('body') or {}, lots, options['containing'])
                    self.stdout.write(f"{len(found)} base(s) sur {len(lots)}")
                    for name, places in found.items():
                        self.stdout.write(f"  {name} : " + ', '.join(
                            f"{stream} ({column})" if column else stream for stream, column in places))
                    return
                self.stdout.write(verify_lots(manifest.get('body') or {}, lots).render())
                return
            proposal = draft(lots, options['key'], options['name'],
                             [_axis(a) for a in options['axis']], _natures(options['nature']))
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc))
        self.stdout.write(json.dumps(proposal.manifest, ensure_ascii=False, indent=2))
        report = self.stderr.write
        report(f"{len(lots)} base(s) connectée(s)")
        for attribute, counts in sorted(proposal.attributes.items()):
            shown = ', '.join(f'{v} ({n})' for v, n in sorted(counts.items())[:6])
            report(f"  {attribute} : {len(counts)} valeur(s) — {shown}")
        for stream, count in proposal.partial_streams.items():
            report(f"  flux « {stream} » : {count} base(s) sur {len(lots)}, non déclaré")
        for stream in proposal.untyped:
            report(f"  flux « {stream} » : type inconnu, ou différent d'une base à l'autre")
        report("  à renseigner : la licence, et si le jeu porte des données personnelles (personal_data)")
        for error in validate(proposal.manifest):
            report(f"  à compléter : {error}")
