# -*- coding: utf-8 -*-
"""
Compare les modeles d'une TACHE sur un echantillon.

Remplace `bench_describer`, qui etait indexe sur une app alors que `describer` n'est pas une
categorie de modele. Un banc `detect` sert l'anonymizer et le cam_analyzer ; un banc par app en
aurait fait deux.

    python manage.py bench --task detect --media media/anonymizer/1/input/Faces_01.jpg
    python manage.py bench --task captioning --media une_image.jpg --models gemma4:12b,gemma4:e4b
    python manage.py bench --task text-generation --media prompt.txt --models qwen3.5:4b --runs 3
    python manage.py bench --task detect-recall --media reference.json --record
    python manage.py bench --task detect-boxes --benchmark faces_wider_val_v1 --record

`detect-recall` (2026-10-10) : le RAPPEL des detecteurs d'une classe contre une reference de
contenants (JSON : media, classe, boites des vehicules par image — `bench.read_recall_reference`).
`--record` range chaque mesure (`ResultEvaluation`), lue ensuite comme note interne du modele.

`detect-speed` (2026-10-11) : le temps PROPRE seul (image copiee en local, modele charge, chauffe
ecartee) sur un echantillon regulier d'un banc « vraies boites ». Comme `detect-boxes` et
`detect-recall`, il va dans la boucle d'ETA commune (secondes par image, cle de catalogue, ce
materiel) — le curseur rapide/qualite de toutes les apps le lit (`eta_estimator.comparable_speeds`).
    python manage.py bench --task detect-speed --benchmark faces_wider_val_v1

`--sweep` (2026-11-26, `ROADMAP §17quater` 2b) : `detect-boxes` et `detect-recall` lus aussi a
chaque cran de `SWEEP_THRESHOLDS`, sur UNE passe des detecteurs au plus bas cran — rappel,
precision (ou detections dans un contenant) et nombre de detections par seuil : le plancher, les
seuils par defaut d'une classe et le surcout de la qualification au-dessus du plancher.
    python manage.py bench --task detect-boxes --benchmark faces_wider_val_v1 --sweep --limit 400

`upscale` (2026-10-14) : agrandissement PAR CONSTRUCTION — chaque image nette est reduite du
facteur du modele, agrandie, puis comparee a l'original (LPIPS, plus bas = mieux). `--record` la
range (`ResultEvaluation`) ; la vitesse va dans la boucle d'ETA (secondes par megapixel).
    python manage.py bench --task upscale --benchmark upscale_div2k_val_v1 --record

`denoise` (2026-12-04) : le meme geste pour les debruiteurs d'image — l'image nette recoit un bruit
CONNU (`bench.DENOISE_SIGMA`, le meme pour chaque modele), le modele la restaure, LPIPS contre
l'original. La mesure departage ceux que le selecteur tire par leur tache.
    python manage.py bench --task denoise --benchmark upscale_div2k_val_v1 --record

`depth-order` (2026-12-01) : l'ORDRE en profondeur des modeles de profondeur installes — de deux
visages annotes d'une meme image dont l'un est nettement plus grand, le plus grand est le plus
proche (`bench.DEPTH_ORDER_PROTOCOL`). `--record` range la part de paires mal classees, image par
image (le tirage en lit l'incertitude) ; la vitesse va dans la boucle d'ETA (secondes par image).
    python manage.py bench --task depth-order --benchmark faces_wider_val_v1 --record

`depth-metric` (2026-12-01) : l'erreur en METRES contre une profondeur MESUREE (laser, lidar —
`dataset_formats.DEPTH_READERS` : DIODE, KITTI) : AbsRel et delta1 par bande de distance, telle que
le modele la rend (les metres) et mise a l'echelle mediane (la forme). `--record` range le delta1
manque, image par image.
    python manage.py bench --task depth-metric --benchmark depth_diode_val_v1

`ocr` (2026-12-05) : la LECTURE de documents contre les tests publiés d'un banc par page
(fr-bench-pdf2md : passage présent, absent, ordre, tableau), juges par le correcteur publie du banc
(librairie vendorisee `benchpdf2md`). Chaque page passe par le contrat OCR, comme au Reader ; la note
est la part de tests reussis, par categorie. Un modele DISTANT se mesure avec la cle et le profil de
confidentialite d'un compte (`--user`). `--record` range la part de tests manques, page par page.
    python manage.py bench --task ocr --benchmark ocr_fr_bench_pdf2md_handwritten_v1
    python manage.py bench --task ocr --benchmark ocr_fr_bench_pdf2md_v1 --limit 120 --user <compte>

Pour `image-to-3d`, l'echantillon est une reference d'objets connus et photographies (`services/object_bench.py`) : l'objet
rendu, recale sur le vrai, se compare a lui vu de tout autour (LPIPS).

Pour `text-generation`, l'echantillon est un fichier TEXTE : le prompt. Le protocole CHARGE
chaque modele sur l'Ollama hote (rampe VRAM — cf. INFRA §crashs) : lancer un modele a la fois,
machine sous les yeux ; refuse sous WAMA_GPU_SAFE_MODE.
"""
import os
from collections import Counter

from django.core.management.base import BaseCommand, CommandError

from wama.model_manager.services.bench import (
    ACCOUNT_BOUND, CANDIDATES, GROUND_TRUTH, RECORDING, SAMPLING, SWEEPING, available_tasks,
    models_for_task, run_bench,
)
from wama.model_manager.services.code_bench import CODE_FIX_TASK


class Command(BaseCommand):
    help = "Compare les modeles d'une tache sur un echantillon (mesures comparables, juge humain)."

    @staticmethod
    def _unranged_said(what: str, m: dict, kept: str) -> str:
        """Ce qu'une panne du fournisseur a laissé sans résultat après tous les tours de reprise : non
        rangé, la mesure d'avant reste, une relance à faire (Fabien, 2026-12-26 : « au-delà des 3
        échecs, on signale simplement et on soumet à la relance »). Les éléments que WAMA n'a pas envoyés
        (`held` : le plafond du jour de la clé, gardé aux échanges) se disent à part — l'appel n'est pas
        parti. Un modèle jamais mesuré n'a rien de rangé avant (relecture à neuf du 2026-12-26)."""
        held = m.get('held') or 0
        why = (f"panne du fournisseur, ou non envoye par WAMA ({held} element(s) en tout) : plafond du jour "
               f"de la cle garde aux echanges, cle absente ou acces que le profil n'ouvre pas" if held else "panne du fournisseur")
        return (f"      NON RANGE {what} sans resultat apres {m.get('rounds', 0)} relance(s) ({why}) "
                f"-- {kept} rangee avant, s'il y en a une, reste ; a relancer"
                + (f" : {m['waiting']} reponse(s) gardee(s) en tout, seul le reste sera refait" if m.get('waiting') else ''))

    def add_arguments(self, parser):
        parser.add_argument('--task', required=True,
                            help=f"Tache a mesurer. Disponibles : {', '.join(available_tasks())}")
        parser.add_argument('--media', default='', help="Chemin de l'echantillon.")
        parser.add_argument('--benchmark', default='',
                            help="Nom d'un banc fige sous la racine des jeux de donnees "
                                 "(`<DATASETS>/benchmarks/<nom>/reference.json`), a la place de --media.")
        parser.add_argument('--models', default='',
                            help="Restreint a ces modeles (noms ou cles, separes par des virgules).")
        parser.add_argument('--conf', type=float, default=0.25,
                            help="Seuil de confiance des familles de detection (defaut 0.25).")
        parser.add_argument('--runs', type=int, default=3,
                            help="Generation de texte : passes mesurees par modele (defaut 3, "
                                 "apres une passe de chauffe non comptee).")
        parser.add_argument('--record', action='store_true',
                            help="detect-recall / detect-boxes / upscale / denoise / depth-order / depth-metric / "
                                 "image-to-3d : "
                                 "range chaque mesure (ResultEvaluation).")
        parser.add_argument('--limit', type=int, default=0,
                            help="detect-boxes / upscale / denoise / image-to-3d : echantillon regulier de N images (0 = tout "
                                 "le jeu) ; "
                                 "detect-speed : idem, 0 = SPEED_SAMPLE images ; "
                                 "depth-order : 0 = DEPTH_ORDER_SAMPLE images ; "
                                 "depth-metric : 0 = tout le jeu.")
        parser.add_argument('--sweep', action='store_true',
                            help="detect-boxes / detect-recall : lit aussi chaque seuil de "
                                 "SWEEP_THRESHOLDS sur une seule passe des detecteurs ; avec "
                                 "--record (detect-boxes), ne range QUE l'etalonnage "
                                 "(score_calibration), jamais la mesure principale.")
        parser.add_argument('--user', default='',
                            help="ocr : le compte (nom d'utilisateur) dont la cle et le profil de "
                                 "confidentialite servent un modele distant.")
        parser.add_argument('--remeasure', action='store_true',
                            help="Avec --record et --models : mesure un modele que ce banc a deja mesure chez "
                                 "un autre fournisseur (sans cela il est refuse : il lit la meme note).")
        parser.add_argument('--pairs', default='',
                            help="translation : les seuls sens mesures (`en-de,de-en`), une mesure "
                                 "par langue qui se reprend langue par langue ; avec --record, la "
                                 "note du modele se complete paire par paire (sans --limit).")

    def handle(self, *args, **options):
        task, media = options['task'], options['media']
        if options['benchmark']:
            from wama.model_manager.services.bench import benchmark_reference
            media = benchmark_reference(options['benchmark'])
        if not os.path.isfile(media):
            raise CommandError(f"Echantillon introuvable : {media}")

        candidates = CANDIDATES[task](media) if task in CANDIDATES else models_for_task(task)
        if not candidates:
            raise CommandError(
                f"Aucun modele installe ne declare la tache '{task}'. "
                f"Verifier avec : python manage.py check_model_taxonomy")

        self.stdout.write(f"Tache '{task}' — {len(candidates)} modele(s) — echantillon {media}\n")

        protocol_options = {}
        if task == 'text-generation':
            protocol_options['runs'] = options['runs']
        elif task != 'captioning':
            protocol_options['conf'] = options['conf']
        if task in RECORDING:
            protocol_options['record'] = options['record']
        if task in SAMPLING:
            protocol_options['limit'] = options['limit']
        if task in SWEEPING:
            protocol_options['sweep'] = options['sweep']
        elif options['sweep']:
            raise CommandError(f"--sweep : protocoles {', '.join(SWEEPING)} seulement")
        if task in ACCOUNT_BOUND and options['user']:
            from django.contrib.auth import get_user_model
            account = get_user_model().objects.filter(username=options['user']).first()
            if account is None:
                raise CommandError(f"--user : compte « {options['user']} » introuvable")
            protocol_options['user'] = account
        elif options['user']:
            raise CommandError(f"--user : protocoles {', '.join(ACCOUNT_BOUND)} seulement")
        if options['pairs']:
            if task != 'translation':
                raise CommandError("--pairs : protocole translation seulement")
            protocol_options['pairs'] = [p.strip() for p in options['pairs'].split(',') if p.strip()]

        if options['remeasure']:
            # Un choix explicite nomme ses modeles : jamais toute une tache remesuree d'un coup.
            if not (options['models'] and options['record']):
                raise CommandError("--remeasure : avec --record et --models seulement")
            protocol_options['remeasure'] = True

        try:
            measures = run_bench(task, media,
                             models=[m for m in options['models'].split(',') if m.strip()] or None,
                             **protocol_options)
        except ValueError as e:
            raise CommandError(str(e))

        # Generation : le debit est la colonne qui compare, et c'est lui qui ordonne.
        generation = task == 'text-generation'
        recall = task in CANDIDATES
        header = f"  {'model':46s} {'outputs':>8s} {'conf.moy':>9s} {'inference':>10s} {'VRAM':>6s}"
        if generation:
            header += f" {'jetons/s':>9s} {'prefill':>9s} {'charg.':>7s}"
        self.stdout.write(header)
        self.stdout.write("  " + "-" * (len(header) - 2))

        def _order(x):
            if generation:
                return (x['error'] is not None, -(x.get('tokens_per_s') or 0))
            if task in ('upscale', 'denoise'):          # LPIPS : plus bas = mieux, par facteur
                return (x['error'] is not None, x.get('scale') or 0, x.get('lpips') or 9)
            if task == 'depth-order':
                return (x['error'] is not None, -(x.get('ordered') or 0))
            if task == 'depth-metric':
                return (x['error'] is not None,
                        -(((x.get('metres') or {}).get('all') or {}).get('delta1') or 0))
            if task == 'ocr':
                return (x['error'] is not None, -(((x.get('scores') or {}).get('all') or {}).get('rate') or 0))
            if task == 'translation':                   # écart au chrF : plus bas = mieux
                return (x['error'] is not None, x.get('chrf_gap') if x.get('chrf_gap') is not None else 101)
            if task == 'image-to-3d':                   # ressemblance tout autour : plus bas = mieux
                return (x['error'] is not None, x.get('lpips') if x.get('lpips') is not None else 2)
            if task == CODE_FIX_TASK:                   # part de tâches échouées : plus bas = mieux
                return (x['error'] is not None, x.get('failed_rate') if x.get('failed_rate') is not None else 2)
            if recall:
                return (x['error'] is not None, -(x.get('recall') or 0))
            return (x['error'] is not None, -(x['outputs'] or 0))

        for m in sorted(measures, key=_order):
            if m.get('measured_on'):
                # Un refus, pas une panne : dit en entier.
                self.stdout.write(self.style.WARNING(f"  {m['model']} : {m['error']}"))
                continue
            if m['error']:
                self.stdout.write(self.style.ERROR(f"  {m['model']:46s} {m['error'][:44]}"))
                continue
            line = (f"  {m['model']:46s} {str(m['outputs']):>8s} "
                     f"{str(m['mean_confidence'] or '—'):>9s} "
                     f"{str(m['inference_s']) + ' s':>10s} "
                     f"{str(m['vram_gb'] or '—'):>6s}")
            if generation:
                load = m.get('load_s')
                line += (f" {str(m.get('tokens_per_s') or '—'):>9s} "
                          f"{str(m.get('prefill_ms')) + ' ms':>9s} "
                          f"{(str(load) + ' s') if load else 'résid.':>7s}")
            if task in ('upscale', 'denoise'):
                line += f"  ×{m.get('scale')}  LPIPS {m.get('lpips')}  {m.get('ms_per_frame')} ms/img"
            elif task == 'detect-speed':
                line += f"  {m.get('ms_per_frame')} ms/img (temps propre)"
            elif task == 'image-to-3d':
                line += (f"  LPIPS {m.get('lpips')}  {m.get('s_per_object')} s/objet  (surface hors de place "
                         f"{m.get('far_rate')}, ecart moyen {m.get('mean_gap')} % de la diagonale)")
            elif task == 'depth-order':
                line += (f"  paires bien classees {m.get('ordered')} sur {m.get('outputs')}"
                         f"  {m.get('ms_per_frame')} ms/img")
            elif task == 'depth-metric':
                whole = (m.get('metres') or {}).get('all') or {}
                form = (m.get('shape') or {}).get('all') or {}
                line += (f"  metres : AbsRel {whole.get('abs_rel')} delta1 {whole.get('delta1')}"
                         f"  forme : AbsRel {form.get('abs_rel')} delta1 {form.get('delta1')}"
                         f"  {m.get('ms_per_frame')} ms/img")
                self.stdout.write(line)
                for name in ('metres', 'shape'):
                    bands = '  '.join(f"{band}m:{row['delta1']}" for band, row in (m.get(name) or {}).items()
                                      if band != 'all' and row.get('pixels'))
                    self.stdout.write(f"      {name:<6s} delta1 par bande  {bands}")
                for group, row in (m.get('groups') or {}).items():
                    self.stdout.write(f"      {group:<10s} metres AbsRel {row.get('abs_rel')} "
                                      f"delta1 {row.get('delta1')}")
                continue
            elif task == 'ocr':
                whole = (m.get('scores') or {}).get('all') or {}
                line += (f"  tests reussis {whole.get('rate')} ({whole.get('passed')}/{whole.get('tests')})"
                         f"  {m.get('s_per_page')} s/page  pages en echec {len(m.get('failures') or {})}")
                self.stdout.write(line)
                if m.get('resumed'):
                    self.stdout.write(f"      pages reprises d'un passage interrompu {m['resumed']}")
                for name, row in sorted((m.get('scores') or {}).items()):
                    if name != 'all':
                        self.stdout.write(f"      {name:<20s} {row['rate']}  ({row['passed']}/{row['tests']})")
                if m.get('unavailable'):
                    self.stdout.write(self._unranged_said(f"{len(m['unavailable'])} page(s)", m, 'la note'))
                continue
            elif task == 'translation':
                gap = m.get('chrf_gap')             # une FRACTION : écart total / (100 × phrases)
                line += (f"  chrF moyen par phrase {round(100 * (1 - gap), 2) if gap is not None else '—'}"
                         f"  {m.get('s_per_sentence')} s/phrase  phrases en echec {len(m.get('failures') or {})}")
                self.stdout.write(line)
                for pair, row in sorted((m.get('scores') or {}).items()):
                    self.stdout.write(f"      {pair:<8s} chrF du corpus {row['chrf']}  ({row['sentences']} phrases)")
                if m.get('resumed'):
                    self.stdout.write(f"      phrases reprises d'un passage interrompu {m['resumed']}")
                if m.get('retried'):
                    self.stdout.write(f"      phrases reprises apres une panne du fournisseur "
                                      f"{m['retried']}, rendues {m.get('recovered', 0)}")
                for pair, count in (m.get('unranged') or {}).items():
                    self.stdout.write(self._unranged_said(f"{pair} : {count} phrase(s)", m, 'la paire'))
                if len(m.get('served_by') or {}) > 1:
                    served = ', '.join(f"{key} {count}" for key, count in m['served_by'].items())
                    self.stdout.write(f"      traduit par : {served}")
                for path, error in list((m.get('failures') or {}).items())[:3]:
                    self.stdout.write(f"      echec {path} : {error[:120]}")
                continue
            elif task == CODE_FIX_TASK:
                verdicts = m.get('verdicts') or {}
                passed = sum(1 for v in verdicts.values() if v == 'passed')
                told = '  '.join(f'{v} {n}' for v, n in sorted(Counter(verdicts.values()).items()))
                self.stdout.write(f"{line}  taches reussies {passed}/{len(verdicts)}  [{told}]")
                continue
            elif recall and 'precision' in m:
                sizes = ' '.join(f"{k}:{v['recall']}" for k, v in sorted((m.get('by_size') or {}).items()))
                line += (f"  rappel {m.get('recall')}  precision {m.get('precision')}"
                         f"  [{sizes}]  {m.get('ms_per_frame')} ms/img")
            elif recall:
                line += (f"  rappel {m.get('recall')}  dans-contenant {m.get('inside_rate')}"
                         f"  {m.get('ms_per_frame')} ms/img")
            self.stdout.write(self.style.WARNING(line + "  ⚠ saturé") if m['saturated'] else line)
            for threshold, row in (m.get('sweep') or {}).items():
                quality = (f"precision {row['precision']}" if 'precision' in row
                           else f"dans-contenant {row.get('inside_rate')}")
                self.stdout.write(f"      seuil {threshold}  rappel {row['recall']}  {quality}"
                                  f"  detections {row['detections']}")

        # Le score d'un modèle sur un jeu qu'il a VU à l'entraînement ne dit pas ce qu'il vaut ailleurs.
        # La mesure n'en est pas changée : c'est une réserve de lecture, dite par la fiche du jeu.
        if options['benchmark']:
            from wama.common.services.datasets import seen_in_training
            seen = seen_in_training(options['benchmark'])
            for m in measures:
                if m['model'] in seen:
                    self.stdout.write(self.style.WARNING(
                        f"  ⚠ {m['model']} a ete entraine sur ce jeu ({seen[m['model']]}) : son score ici "
                        f"le surestime peut-etre."))

        # Un banc jugé contre une VÉRITÉ (`GROUND_TRUTH`) dit une qualité ; le rappel ne vaut que
        # sans elle (revérification du 2026-12-02 : la condition lisait « sait ranger », et la
        # vitesse range sans vérité).
        if task not in GROUND_TRUTH:
            self.stdout.write(self.style.NOTICE(
                "\nCe sont des mesures COMPARABLES, pas des notes de qualite : compter des sorties ne "
                "dit pas si elles sont justes. Sans verite terrain, ce tableau classe des candidats a "
                "essayer — le juge final reste humain."))
