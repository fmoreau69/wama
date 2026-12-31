"""Les anciens lots « même fichier » : une card source et ses variations (`services/lot_alignment`).

Sans option, RIEN ne change : chaque lot est listé avec ce qu'il deviendrait, ou la raison pour laquelle il reste tel
quel. Un lot ne se transforme que NOMMÉ, un par un (Fabien, 2026-12-29 : « chacun après son accord »).

    python manage.py align_variation_lots                          # la liste
    python manage.py align_variation_lots --apply transcriber:442  # CE lot
    python manage.py align_variation_lots --revert <fichier>       # le rend à sa forme d'avant

Chaque transformation écrit son compte rendu dans `logs/lot_alignment/` : c'est lui que `--revert` relit.
"""
import json
from datetime import datetime
from pathlib import Path

from django.apps import apps as django_apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from wama.common.services import lot_alignment
from wama.common.utils.batch_common import batch_model_for
from wama.common.utils.detail_registry import DetailRegistry


def lot_models():
    """`[(modèle de lot, modèle de card)]` des files de WAMA."""
    for model in django_apps.get_models():
        if any(field.name == 'user' for field in model._meta.fields):
            lots = batch_model_for(model)
            if lots is not None and lots is not model:
                yield lots, model


def surface(model) -> str:
    """Le nom d'une file : l'app, ou `app.domaine` quand elle en a plusieurs, chacune avec ses lots."""
    return DetailRegistry.surface_of(model) or model._meta.app_label


class Command(BaseCommand):
    help = "Liste les lots « même fichier » et transforme CELUI qu'on nomme en une card source et ses variations."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument('--apply', metavar='APP:LOT', help="Transformer ce lot, et lui seul.")
        group.add_argument('--revert', metavar='FILE', help="Rendre à sa forme d'avant le lot de ce compte rendu.")
        parser.add_argument('--user', default='', help="Lister les lots de ce compte seulement.")

    def handle(self, *args, **options):
        if options['apply']:
            return self._apply(options['apply'])
        if options['revert']:
            return self._revert(Path(options['revert']))
        ready = kept = 0
        for lots, model in lot_models():
            rows = lots.objects.select_related('user').order_by('pk')
            for lot in rows.filter(user__username=options['user']) if options['user'] else rows:
                found = lot_alignment.judge(lot, model)
                if found is None:
                    continue
                said = f"{surface(model)}:{lot.pk} ({len(found['cards'])} cards, compte {lot.user_id})"
                if found['why']:
                    kept += 1
                    self.stdout.write(f"  reste   {said} : {found['why']}")
                else:
                    ready += 1
                    plan = ' ; '.join(f"{name} = {values}" for name, values in found['plan'].items())
                    self.stdout.write(self.style.SUCCESS(f"  prêt    {said} : {plan}"))
        self.stdout.write(f"{ready} lot(s) à transformer, un par un (--apply app:lot) ; {kept} restent tels quels.")

    def _apply(self, asked):
        app, _, number = asked.partition(':')
        pair = [(lots, model) for lots, model in lot_models() if surface(model) == app]
        lot, model = next(((lots.objects.get(pk=number), model) for lots, model in pair
                           if number.isdecimal() and lots.objects.filter(pk=number).exists()), (None, None))
        if lot is None:
            raise CommandError(f"Aucun lot « {asked} ».")
        try:
            done = lot_alignment.align(lot, model)
        except lot_alignment.NotAligned as reason:
            raise CommandError(f"Le lot {asked} reste tel quel : {reason}.")
        folder = Path(settings.BASE_DIR) / 'logs' / 'lot_alignment'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{app}_{lot.pk}_{datetime.now():%Y%m%dT%H%M%S}.json"
        path.write_text(json.dumps(done, indent=1), encoding='utf-8')
        self.stdout.write(self.style.SUCCESS(
            f"Lot {asked} : {len(done['cards'])} variations sous la card source #{done['source']}. Retour : --revert {path}"))

    def _revert(self, path):
        try:
            done = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as reason:
            raise CommandError(f"Compte rendu illisible : {reason}")
        told = lot_alignment.undo(done)
        self.stdout.write(self.style.SUCCESS(
            f"{done['app']}:{done['lot']} : {told['cards']} card(s) rendue(s) au lot, card source "
            + ("retirée." if told['source_removed'] else "gardée (elle a servi).")))
