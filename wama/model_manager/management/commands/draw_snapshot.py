"""`draw_snapshot` — la PHOTO DES TIRAGES, l'instrument des essais/erreurs sur les notes.

    manage.py draw_snapshot --save avant          # photographier, enregistrer
    … ajuster (synchro des bancs, pont, seuil, code du sélecteur) …
    manage.py draw_snapshot --compare avant       # rephotographier : les tirages qui ont CHANGÉ

Ce qui est photographié et pourquoi la machine est posée : `services/draw_snapshot.py`. Lecture
seule ; la photo s'enregistre dans `logs/draw_snapshots/<nom>.json`.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from wama.model_manager.services import draw_snapshot


class Command(BaseCommand):
    help = ("Photographie le modèle que chaque tirage déclaré retient (apps, process par tâche, "
            "assistant, développement, briques communes comme le traducteur), par compte, état de "
            "la machine et cran du curseur ; "
            "--compare dit nommément les tirages qui ont changé depuis une photo enregistrée.")

    def add_arguments(self, parser):
        parser.add_argument('--save', metavar='NOM', help="Enregistrer la photo sous ce nom.")
        parser.add_argument('--compare', metavar='NOM',
                            help="Comparer à la photo enregistrée sous ce nom.")
        parser.add_argument('--user', action='append', default=None, metavar='LOGIN',
                            help="Compte à photographier (répétable ; « system » = sans compte). "
                                 "Défaut : le système et chaque administrateur actif.")
        parser.add_argument('--family', action='append', default=None,
                            choices=draw_snapshot.FAMILIES,
                            help="Ne photographier que cette famille de tirages (répétable).")
        parser.add_argument('--state', action='append', default=None,
                            choices=tuple(draw_snapshot.MACHINE_STATES),
                            help="État de la machine (répétable). Défaut : tous.")
        parser.add_argument('--show', metavar='MOTIF', default='',
                            help="Afficher les tirages dont l'étiquette contient ce motif, avec les "
                                 "modèles considérés.")

    def handle(self, *args, **opts):
        accounts = None
        if opts['user']:
            users = get_user_model().objects
            accounts = []
            for login in opts['user']:
                if login == 'system':
                    accounts.append(None)
                    continue
                user = users.filter(username=login).first()
                if user is None:
                    raise CommandError(f"compte inconnu : {login}")
                accounts.append(user)
        if opts['compare'] and not draw_snapshot.snapshot_path(opts['compare']).exists():
            raise CommandError(f"aucune photo « {opts['compare']} » : "
                               f"{draw_snapshot.snapshot_path(opts['compare'])}")
        before = draw_snapshot.load(opts['compare']) if opts['compare'] else None

        shot = draw_snapshot.take(accounts=accounts, families=opts['family'],
                                  states=opts['state'])
        draws = shot['draws']
        errors = [label for label, result in draws.items() if result.get('error')]
        self.stdout.write(f"{len(draws)} tirages photographiés ({', '.join(shot['accounts'])} ; "
                          f"états {', '.join(shot['states'])} ; curseur "
                          f"{', '.join(map(str, shot['cursors']))}) — {len(errors)} en erreur.")
        for label in errors[:20]:
            self.stdout.write(self.style.WARNING(f"  {label} : {draws[label]['error']}"))
        if opts['show']:
            for label, result in sorted(draws.items()):
                if opts['show'] in label:
                    self.stdout.write(f"  {label} → {result.get('chosen') or '—'} "
                                      f"[{result.get('stage', '')}] considérés : "
                                      f"{', '.join(result.get('considered') or []) or '—'}")
        if opts['save']:
            path = draw_snapshot.save(shot, opts['save'])
            self.stdout.write(f"Enregistrée : {path}")
        if before is not None:
            diff = draw_snapshot.compare(before, shot)
            self.stdout.write(f"\nComparée à « {opts['compare']} » : {len(diff['changed'])} tirages "
                              f"changent, {diff['unchanged']} inchangés, {len(diff['appeared'])} "
                              f"nouveaux, {len(diff['vanished'])} disparus.")
            for label, old, new in diff['changed']:
                self.stdout.write(f"  {label} : {old.get('chosen') or '—'} [{old.get('stage', '')}]"
                                  f" → {new.get('chosen') or '—'} [{new.get('stage', '')}]")
            for title, labels in (('nouveaux', diff['appeared']), ('disparus', diff['vanished'])):
                if labels:
                    self.stdout.write(f"  {title} : " + ', '.join(labels[:30])
                                      + (f" (+{len(labels) - 30})" if len(labels) > 30 else ''))
