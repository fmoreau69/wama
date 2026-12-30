"""Campagne de bascules ⚑ du Cam Analyzer (`utils.flag_campaign`) — sous WSL, processeur seul.

    manage.py cam_flag_campaign <session> --run                       chaque bascule inversée, seule
    manage.py cam_flag_campaign <session> --run --cases "a=1,b=0;c=1" des combinaisons données
    manage.py cam_flag_campaign <session> --report                    le tableau, contre l'état de la session — et,
                                                                      pour une bascule de géométrie, contre le témoin
                                                                      « relearn=1 » (mesures réapprises, rien d'autre)
    manage.py cam_flag_campaign <session> --copy "a=1,b=0" --name "…" une vraie copie, réglée ainsi
    manage.py cam_flag_campaign <copie> --against <originale>         deux sessions, chacune dans son état

Les essais n'écrivent RIEN en base : chacun tourne dans un processus dont la connexion est en lecture seule. Leurs
résultats sont des fichiers (`--out`), et un essai déjà joué sur les mêmes entrées n'est pas rejoué : la campagne
s'arrête et se reprend. `--copy` est le seul geste qui écrive, et il ne touche pas la session d'origine.
"""
import json
import os
import subprocess
import sys
import time

from django.core.management.base import BaseCommand, CommandError

DECISIONS = {'gain': 'GAIN', 'loss': 'PERTE', 'mixed': 'PARTAGÉ', 'even': 'égal', 'population': 'population changée',
             'unmeasured': 'NON MESURÉ'}


class Command(BaseCommand):
    help = "Essaie des combinaisons de bascules du Cam Analyzer sans rien écrire, et les compare."

    def add_arguments(self, parser):
        parser.add_argument('session', help="identifiant de la session, ou son début")
        parser.add_argument('--run', action='store_true')
        parser.add_argument('--report', action='store_true')
        parser.add_argument('--copy', metavar='CHANGES')
        parser.add_argument('--against', metavar='SESSION', help="session à laquelle comparer celle-ci")
        parser.add_argument('--name')
        parser.add_argument('--cases', help="essais séparés par « ; » ; défaut : chaque bascule inversée, seule")
        parser.add_argument('--jobs', type=int, default=3)
        parser.add_argument('--out', help="dossier des résultats")
        parser.add_argument('--one', metavar='CHANGES', help="joue UN essai dans ce processus (usage interne)")

    def handle(self, *args, **options):
        from wama_lab.cam_analyzer.models import AnalysisSession
        from wama_lab.cam_analyzer.utils import flag_campaign as campaign

        def named(start):
            found = list(AnalysisSession.objects.filter(id__startswith=start)[:2])
            if len(found) != 1:
                raise CommandError(f"{len(found)} session(s) commencent par « {start} »")
            return found[0]
        session = named(options['session'])
        folder = options['out'] or self._folder(session)
        os.makedirs(folder, exist_ok=True)
        try:
            if options['one'] is not None:
                return self._one(campaign, session, campaign.parse_changes(options['one']), folder)
            if options['copy']:
                return self._copy(campaign, session, campaign.parse_changes(options['copy']), options['name'])
            if options['against']:
                return self._against(campaign, session, named(options['against']), folder, options)
            if options['run']:
                cases = ([{}] + [campaign.parse_changes(c) for c in options['cases'].split(';')]
                         if options['cases'] else campaign.one_at_a_time(session))
                if any(campaign.relearns(c) for c in cases):
                    cases.insert(1, {campaign.WITNESS: True})
                self._run(campaign, session, cases, folder, max(1, options['jobs']))
            if options['report'] or options['run']:
                self._report(campaign, session, folder)
        except ValueError as exc:
            raise CommandError(str(exc))

    @staticmethod
    def _folder(session):
        from django.conf import settings
        from wama.common.utils.media_paths import app_media_dir
        return os.path.join(settings.MEDIA_ROOT, app_media_dir('cam_analyzer', session.user_id, 'output'),
                            'flag_campaign', str(session.id))

    @staticmethod
    def _path(folder, name):
        return os.path.join(folder, f'{name}.json')

    def _load(self, folder, name, signature):
        """Le résultat rangé d'un essai, s'il a été joué sur les entrées du moment."""
        try:
            with open(self._path(folder, name), encoding='utf-8') as f:
                found = json.load(f)
        except (OSError, ValueError):
            return None
        return found if found.get('inputs') == signature else None

    def _one(self, campaign, session, changes, folder):
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute('SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY')
        started = time.time()
        found = campaign.replay(session, changes)
        found['seconds'] = round(time.time() - started)
        path = self._path(folder, campaign.case_name(changes))
        with open(path + '.part', 'w', encoding='utf-8') as f:
            json.dump(found, f, default=float)
        os.replace(path + '.part', path)
        self.stdout.write(f"{found['case']} : {found['seconds']} s")

    def _run(self, campaign, session, cases, folder, jobs):
        signature = campaign.inputs_signature(session)
        cases = list({campaign.case_name(c): c for c in cases}.values())      # le même essai demandé deux fois
        waiting = [c for c in cases if not self._load(folder, campaign.case_name(c), signature)]
        self.stdout.write(f"{len(cases)} essais, {len(waiting)} à jouer, {jobs} à la fois → {folder}")
        running = {}
        while waiting or running:
            while waiting and len(running) < jobs:
                name = campaign.case_name(waiting[0])
                changes = ','.join(f'{k}={int(v)}' for k, v in waiting.pop(0).items())
                log = open(self._path(folder, name)[:-5] + '.log', 'w', encoding='utf-8')
                running[name] = (subprocess.Popen(
                    [sys.executable, sys.argv[0], 'cam_flag_campaign', str(session.id), f'--one={changes}',
                     '--out', folder], stdout=log, stderr=subprocess.STDOUT), log)
            for name, (process, log) in list(running.items()):
                if process.poll() is not None:
                    log.close()
                    del running[name]
                    self.stdout.write(f"{name} : {'joué' if process.returncode == 0 else 'ÉCHEC, voir ' + log.name}"
                                      f" ({len(waiting)} en attente)")
                    self.stdout.flush()
            time.sleep(2)

    def _against(self, campaign, session, other, folder, options):
        """Deux sessions du même enregistrement, chacune rejouée dans SON état et son dossier."""
        results = []
        for one, where in ((other, os.path.join(folder, f'against-{other.id}')), (session, folder)):
            os.makedirs(where, exist_ok=True)
            self._run(campaign, one, [{}], where, 1)
            result = self._load(where, 'base', campaign.inputs_signature(one))
            if result is None:
                raise CommandError(f"« {one.name} » n'a pas pu être rejouée : lire {self._path(where, 'base')[:-5]}.log")
            results.append(result)
        self.stdout.write(f"\nAvant : {other.name}\nAprès : {session.name}")
        row = campaign.compare(*results, same_inputs=False)
        self._show(campaign, {**row, 'case': 'session contre session'}, everything=True)

    def _report(self, campaign, session, folder):
        signature = campaign.inputs_signature(session)
        base = self._load(folder, 'base', signature)
        if base is None:
            raise CommandError("aucune référence jouée sur les entrées actuelles de la session : lancer --run")
        witness = self._load(folder, campaign.case_name({campaign.WITNESS: True}), signature)
        rows = []
        for entry in sorted(os.listdir(folder)):
            if entry.endswith('.json') and entry not in ('base.json', 'report.json'):
                case = self._load(folder, entry[:-5], signature)
                if case is None:
                    self.stdout.write(f"{entry[:-5]} : autres entrées que celles du moment, écarté")
                else:
                    judged_by_witness = bool(case['relearned'] and witness and campaign.WITNESS not in case['changes'])
                    rows.append({**campaign.compare(witness if judged_by_witness else base, case),
                                 'reference': 'relearn' if judged_by_witness else 'base'})
        with open(self._path(folder, 'report'), 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)
        order = list(DECISIONS)
        for row in sorted(rows, key=lambda r: (order.index(r['decision']), r['case'])):
            self._show(campaign, row)

    def _show(self, campaign, row, everything=False):
        """Une ligne par essai, puis une par mesure qui bouge (`everything` : par mesure jugée)."""
        self.stdout.write(f"\n{DECISIONS[row['decision']]:<9} {row['case']}"
                          + (f"  (amont non rejoué : {', '.join(row['stored_upstream'])})"
                             if row['stored_upstream'] else '')
                          + ('  (plan de sol recalculé)' if row['ground_recomputed'] else '')
                          + ('' if not row['relearned'] else '  (contre le témoin réappris)'
                             if row.get('reference') == 'relearn' else '  (mesures réapprises)'))
        if row['unmeasured']:
            self.stdout.write(f"    ? non mesuré : {', '.join(campaign.JUDGES[j][0] for j in row['unmeasured'])}")
        for judge, change in row['judges'].items():
            moved = change['verdict'] in ('better', 'worse')
            if moved or (everything and change['verdict'] == campaign.SAME):
                label, unit = campaign.JUDGES[judge]
                k = 100 if unit == '%' else 1
                sign = {'better': '+', 'worse': '−'}.get(change['verdict'], '=')
                self.stdout.write(
                    f"    {sign} {label} : {k * change['before']:.2f} → "
                    f"{k * change['after']:.2f} {unit} (écart {k * change['low']:+.2f} à {k * change['high']:+.2f}"
                    f"{' ; non confirmé sur les deux moitiés' if moved and not change['confirmed'] else ''})")

    def _copy(self, campaign, session, changes, name):
        from wama_lab.cam_analyzer.utils.session_copy import copy_session
        new = copy_session(session, name or f'{session.name} — {campaign.case_name(changes)} (copie)')
        config = new.config or {}
        config['features'] = {**(config.get('features') or {}), **changes}
        new.config = config
        new.save(update_fields=['config'])
        self.stdout.write(f'{new.id}  {new.name}')
