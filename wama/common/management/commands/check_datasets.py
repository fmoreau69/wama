"""
Contrôle des JEUX DE DONNÉES — le corpus `manifests/datasets/` confronté au partage, en lecture seule.

    python manage.py check_datasets                         # présence, bancs, dérivations
    python manage.py check_datasets --fingerprint wider_face faces_merged
                                                            # recompte et compare l'empreinte du dossier
    python manage.py check_datasets --weights               # ce que les poids disent de leur entraînement
    python manage.py check_datasets --common-images license_plates_f8vsn license_plate_recognition_rxg4e
                                                            # photos du premier qu'on retrouve dans le second
    python manage.py check_datasets --common-images face_tracking face_tracking
                                                            # photos présentes dans plusieurs découpages

Chaque nuit (`nightly_scenarios`, stage `consistency`) : chaque jeu désigné est-il à sa place, chaque
banc cité a-t-il sa référence, chaque source d'un dérivé a-t-elle sa fiche, et quel dossier rangé sous
`sources/`, `derived/` ou `archives/` n'en a pas. Le résultat est écrit (`logs/datasets_report.json`,
daté) : la page du registre le lit et n'interroge jamais le partage.

`--weights` est joué la nuit aussi : un modèle qu'on installe arrive avec le nom du jeu qui l'a entraîné, et
si ce jeu est un de nos bancs, sa fiche doit le dire. Vécu le 2026-12-04 : cinq modèles de plaques avaient vu
le jeu qui les mesurait.

L'empreinte (`--fingerprint`) et les images communes (`--common-images`) ne sont pas jouées la nuit : elles parcourent tout le dossier, et deux jeux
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

        parser.add_argument('--weights', action='store_true',
                            help="Lire dans les poids installés le jeu qui les a entraînés, et le chercher "
                                 "dans les fiches.")
        parser.add_argument('--common-images', nargs=2, metavar=('KEY', 'OTHER'),
                            help="Chercher, à l'image, les photos du premier jeu dans le second (long).")

    def handle(self, *args, **options):
        from wama.common.services import datasets
        corpus = datasets.manifests()
        measure = datasets.measure_presence(corpus=corpus)
        problems = [f"{key} : cite « {parent} », qui n'a pas de fiche"
                    for key, parent in datasets.unresolved_links(corpus)]
        if options['weights']:
            trainings, silent = datasets.trainings_in_weights()
            self.stdout.write(f"  {len(trainings)} poids disent leur jeu d'entraînement"
                              + (f", {len(silent)} n'en disent rien : {', '.join(silent)}" if silent else ''))
            if silent and not trainings:
                problems.append("aucun poids lu : leurs chemins sont écrits pour un autre hôte (WSL / Windows) ?")
            problems += [f"{key} : {model} a été entraîné dessus ({stated}), sa fiche ne le dit pas"
                         for key, model, stated in datasets.unlisted_trainings(trainings, corpus)]
        if not measure['reachable']:
            # Le dernier rapport est GARDÉ : le partage muet ne dit rien de la présence des jeux.
            for problem in problems:
                self.stdout.write(self.style.ERROR(f"  {problem}"))
            self.stdout.write(self.style.WARNING(
                f"Partage injoignable : {measure['root']}" + self._named(problems, ' ; sans lui, ')))
            raise SystemExit(1 if problems else 3)
        datasets.write_report(measure)
        problems += [f"{key} : dossier absent du partage" for key, there in measure['present'].items() if not there]
        problems += [f"{key} : archive absente du partage" for key, there in measure['archives'].items() if not there]
        problems += [f"banc « {name} » cité, sans référence sur le partage"
                     for name, there in measure['benchmarks'].items() if not there]
        problems += [f"{folder} : rangé sur le partage, sans fiche" for folder in measure['unlisted']]

        def on_share(key):
            if key not in corpus:
                raise CommandError(f"jeu inconnu : {key} (connus : {', '.join(sorted(corpus))})")
            source = (corpus[key].get('body') or {}).get('source') or {}
            if source.get('type') != 'share':
                raise CommandError(f"{key} n'est pas sur le partage : aucun dossier à parcourir")
            return source, Path(measure['root']) / source['ref']

        if options['common_images']:
            problems += self._common_images(*options['common_images'], corpus, on_share)
        for key in options['fingerprint']:
            source, folder = on_share(key)
            found = datasets.listing_fingerprint(folder)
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
                   f"{len(measure['benchmarks'])} banc(s) cité(s), {len(problems)} écart(s)" + self._named(problems))
        self.stdout.write((self.style.ERROR if problems else self.style.SUCCESS)(summary))
        if problems:
            raise SystemExit(1)

    @staticmethod
    def _named(problems, lead=' : ') -> str:
        """Les premiers écarts, dans la DERNIÈRE ligne : c'est la seule que garde le contrôle de la nuit."""
        return lead + ' · '.join(problems[:2]) + (' …' if len(problems) > 2 else '') if problems else ''

    def _common_images(self, key, other, corpus, on_share) -> list:
        """Les photos de `key` retrouvées dans `other`, par découpage de `other`, confrontées à ce que dit la
        fiche (`overlaps`). Le même jeu deux fois : ses photos présentes dans plusieurs découpages."""
        from wama.common.services.datasets import ancestors
        from wama.common.utils.image_overlap import folder_fingerprints, photo_name, photos_by_part
        first = folder_fingerprints(on_share(key)[1])
        second = first if other == key else folder_fingerprints(on_share(other)[1])
        empty = [k for k, side in ((key, first), (other, second)) if not side[0]]
        if empty:
            return [f"{' et '.join(dict.fromkeys(empty))} : aucune image à comparer (jeu en archive ?)"]
        photos, parts = photos_by_part(first, second, same_folder=other == key)
        self.stdout.write(f"  {key} → {other} : {photos} photo(s) sur {len({photo_name(p) for p in first[0]})} "
                          f"({', '.join(f'{part} : {n}' for part, n in parts.items()) or 'aucune'}) ; "
                          f"sans empreinte : {first[3]} et {second[3]}")
        stated = next((link for link in (corpus[key].get('body') or {}).get('overlaps') or []
                       if link['dataset'] == other), None)
        if stated and (stated['photos'], stated['parts']) != (photos, parts):
            return [f"{key} : {photos} photo(s) communes avec {other} {parts}, sa fiche dit "
                    f"{stated['photos']} {stated['parts']}"]
        if photos and not stated and other not in ancestors(key, corpus) and key not in ancestors(other, corpus):
            return [f"{key} : {photos} photo(s) communes avec {other}, sa fiche ne le dit pas (`overlaps`)"]
        return []
