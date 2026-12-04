"""
Contrôle des JEUX DE DONNÉES — le corpus `manifests/datasets/` confronté au partage, en lecture seule.

    python manage.py check_datasets                         # présence, bancs, dérivations
    python manage.py check_datasets --fingerprint wider_face faces_merged
                                                            # recompte et compare l'empreinte du dossier

Chaque nuit (`nightly_scenarios`, stage `consistency`) : chaque jeu désigné est-il à sa place, chaque
banc cité a-t-il sa référence, chaque source d'un dérivé a-t-elle sa fiche, et quel dossier rangé sous
`sources/`, `derived/` ou `archives/` n'en a pas. Le résultat est écrit (`logs/datasets_report.json`,
daté) : la page du registre le lit et n'interroge jamais le partage.

L'empreinte (`--fingerprint`) n'est pas jouée la nuit : elle parcourt tout le dossier, et deux jeux
comptent plus d'un million de fichiers. Rien n'est jamais corrigé ni effacé par cette commande.

Codes : 0 tout va bien · 1 un écart · 3 partage injoignable (le contrôle nocturne SAUTE, ni succès ni
échec).
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Confronte les manifestes de jeux de données au partage (lecture seule) et écrit le rapport."

    def add_arguments(self, parser):
        parser.add_argument('--fingerprint', nargs='+', default=[], metavar='KEY',
                            help="Recalculer l'empreinte de ces jeux et la comparer à leur fiche (long).")

    def handle(self, *args, **options):
        from wama.common.services import datasets
        corpus = datasets.manifests()
        measure = datasets.measure_presence(corpus=corpus)
        problems = [f"{key} : dérive de « {parent} », qui n'a pas de fiche"
                    for key, parent in datasets.unresolved_links(corpus)]
        if not measure['reachable']:
            # Le dernier rapport est GARDÉ : le partage muet ne dit rien de la présence des jeux.
            for problem in problems:
                self.stdout.write(self.style.ERROR(f"  {problem}"))
            self.stdout.write(self.style.WARNING(f"Partage injoignable : {measure['root']}"))
            raise SystemExit(1 if problems else 3)
        datasets.write_report(measure)
        problems += [f"{key} : dossier absent du partage" for key, there in measure['present'].items() if not there]
        problems += [f"{key} : archive absente du partage" for key, there in measure['archives'].items() if not there]
        problems += [f"banc « {name} » cité, sans référence sur le partage"
                     for name, there in measure['benchmarks'].items() if not there]
        problems += [f"{folder} : rangé sur le partage, sans fiche" for folder in measure['unlisted']]

        for key in options['fingerprint']:
            if key not in corpus:
                raise CommandError(f"jeu inconnu : {key} (connus : {', '.join(sorted(corpus))})")
            source = (corpus[key].get('body') or {}).get('source') or {}
            if source.get('type') != 'share':
                raise CommandError(f"{key} n'est pas sur le partage : pas d'empreinte de dossier")
            found = datasets.listing_fingerprint(Path(measure['root']) / source['ref'])
            stated = source.get('fingerprint') or {}
            self.stdout.write(f"  {key} : {found['files']} fichiers, {found['bytes']} octets, "
                              f"{found['listing_sha256']}")
            if not stated:
                problems.append(f"{key} : la fiche ne porte pas d'empreinte")
            elif any(stated.get(k) != found[k] for k in found):
                problems.append(f"{key} : le dossier n'est plus celui que sa fiche décrit "
                                f"({stated.get('files')} fichiers, {stated.get('bytes')} octets)")

        for problem in problems:
            self.stdout.write(self.style.ERROR(f"  {problem}"))
        summary = (f"{len(corpus)} jeu(x) au registre, {len(measure['present'])} sur le partage, "
                   f"{len(measure['benchmarks'])} banc(s) cité(s), {len(problems)} écart(s)")
        self.stdout.write((self.style.ERROR if problems else self.style.SUCCESS)(summary))
        if problems:
            raise SystemExit(1)
