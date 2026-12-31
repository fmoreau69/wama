"""Écrit la référence du banc de la durée des passages (`transcriber/pass_length.py`) : six plages
d'enregistrements déjà en médiathèque système, désignées et non copiées.

    manage.py build_speech_passages            # la montre
    manage.py build_speech_passages --write    # l'écrit dans benchmarks/<banc>/reference.json du partage
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Construit la référence du banc de la durée des passages (transcription)"

    def add_arguments(self, parser):
        parser.add_argument('--write', action='store_true', help="L'écrire sur le partage des jeux")

    def handle(self, *args, **options):
        from wama.model_manager.services.bench import benchmark_reference
        from wama.transcriber.pass_length import build_reference
        reference = build_reference()
        text = json.dumps(reference, ensure_ascii=False, indent=1)
        for e in reference['entries']:
            self.stdout.write(f"  {e['name']} : {e['start']:.1f} à {e['end']:.1f} s, {e['words']} mots")
        if not options['write']:
            return
        path = Path(benchmark_reference(reference['name']))
        if path.is_file() and path.read_text(encoding='utf-8') != text:
            raise CommandError(f"{path} porte déjà d'autres extraits : un banc qui change prend un nom neuf "
                               "(les réglages mesurés sur l'ancien ne vaudraient plus)")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        self.stdout.write(self.style.SUCCESS(str(path)))
