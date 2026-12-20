"""
Faire ENTRER un jeu publié sur le partage des jeux, tel que son manifeste `dataset` le déclare.

    python manage.py acquire_dataset flores_plus                 # plan : dépôt, révision, fichiers, place
    python manage.py acquire_dataset flores_plus --apply --user <compte>

Le patron de `WAMA_APPRENTISSAGE §8ter` (« Premiers jeux entrés », 2026-12-01), joué jusqu'ici par un
script de session à chaque jeu : le jeu tel que publié sous `sources/<jeu>/<version>/`, chaque fichier
confronté à l'empreinte que la source publie AVANT d'être rangé, sa provenance dans `README.wama.md`.
Le geste est `datasets.acquire` ; cette commande ne fait que l'appeler et dire ce qu'il rend.

`--user` : le jeton Hugging Face de ce compte (règle des clés personnelles) — un jeu à accès contrôlé
exige que SON compte Hugging Face en ait accepté les conditions. Sans `--user`, le jeton de l'instance.

L'empreinte rendue (`files`, `bytes`, `listing_sha256`) se recopie dans la fiche du jeu
(`body.source.fingerprint`) ; `check_datasets --fingerprint <clé>` la recompte ensuite.
"""
import json

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Tire un jeu publié par son manifeste `dataset`, le vérifie et le range sur le partage."

    def add_arguments(self, parser):
        parser.add_argument('key', help="Clé du manifeste `dataset` (manifests/datasets/<clé>.json).")
        parser.add_argument('--apply', action='store_true',
                            help="Télécharger et ranger ; sans lui, le plan seul.")
        parser.add_argument('--user', default='',
                            help="Compte dont le jeton Hugging Face est employé.")

    def handle(self, *args, **options):
        from django.contrib.auth import get_user_model

        from wama.common.services import datasets
        user = None
        if options['user']:
            user = get_user_model().objects.filter(username=options['user']).first()
            if user is None:
                raise CommandError(f"compte inconnu : {options['user']}")
        result = datasets.acquire(options['key'], user=user, apply=options['apply'], say=self.stdout.write)
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=1))
        if not result.get('ok'):
            raise CommandError(result.get('error') or 'échec')
