"""
`manage.py unified_index` — le RELEVÉ de l'indice unifié des notes tierces. Il n'écrit rien au
catalogue : la capacité de chaque modèle s'y écrit à la synchro des bancs (`benchmark_sync.
synchronize`, marche 2) ; le cache disque des sources se rafraîchit s'il a vieilli, comme à la
synchro. Par famille (tâche, nature, langue) : les bancs reliés, à part et signalés, la tête de
l'indice, et avec `--stability` la stabilité mesurée aux seuils de recouvrement demandés
(`unified_index.stability`) ; puis l'indice SERVI au tirage (`served_index`) : les familles
servies, les écartées avec leur raison, et l'ancrage proposé d'une famille qui n'en a pas de figé.
`--characteristics` (2026-12-23) : le calibrage des caractéristiques — paramètres et MoE — sur les
mêmes notes (`model_quality.characteristics_calibration`).
Décisions : `PROSPECTION_PIPELINE.md`, « Indice unifié » ; plan : `WAMA_QUALITE §10.13` M8.
"""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Relevé de l'indice unifié des notes tierces (n'écrit rien au catalogue)."

    def add_arguments(self, parser):
        parser.add_argument('--task', default='', help='Une seule tâche (ex. transcription).')
        parser.add_argument('--top', type=int, default=5, help='Modèles affichés en tête par famille.')
        parser.add_argument('--stability', type=int, action='append', default=[], metavar='SEUIL',
                            help='Mesurer la stabilité à ce seuil de recouvrement (répétable).')
        parser.add_argument('--repeats', type=int, default=12)
        parser.add_argument('--characteristics', action='store_true',
                            help="Calibrer les caractéristiques (paramètres, MoE) sur les notes "
                                 "sourcées, échelle par échelle (`model_quality.characteristics_"
                                 "calibration`), au lieu du relevé de l'indice.")

    def handle(self, *args, **opts):
        from wama.model_manager.services import unified_index as ui
        missing = []
        obs = ui.index_observations(cache='read', missing=missing)
        if missing:
            self.stdout.write('sources ou catégories absentes du relevé : ' + ', '.join(missing))
        if opts['characteristics']:
            return self._characteristics(obs, opts['task'])
        for family, rows in sorted(ui.families(obs).items(), key=lambda kv: -len(kv[1])):
            if opts['task'] and family[0] != opts['task']:
                continue
            # L'ancrage FIGÉ de la famille quand elle en a un (`ANCHORS`), dérivé sinon.
            frozen = list(ui.ANCHORS.get(ui.family_label(family)) or ()) or None
            result = ui.family_index(rows, anchor=frozen)
            self.stdout.write(f"{' · '.join(p for p in family if p)} — {len(rows)} notes ; "
                              f"reliés {len(result['linked'])}, à part {len(result['apart'])}, "
                              f"signalés {len(result['flagged'])}")
            for scale, r in sorted(result['flagged'].items()):
                self.stdout.write(f"   signalé : {scale} (corrélation sans lui : "
                                  f"{'—' if r is None else f'{r:.2f}'})")
            fit = result['fit']
            if not fit:
                continue
            names = {o['key']: o['name'] for o in rows}
            ranked = sorted(fit['theta'].items(), key=lambda kv: -kv[1])[:opts['top']]
            self.stdout.write(f"   {len(fit['theta'])} modèles, ancrage de {len(fit['anchor'])}")
            for key, value in ranked:
                self.stdout.write(f"   {value:+.2f} ± {fit['se'][key]:.2f}  {names.get(key, key)}")
            for threshold in opts['stability']:
                st = ui.stability(rows, threshold, repeats=opts['repeats'], anchor=frozen)
                self.stdout.write(
                    f"   seuil {threshold} : " + ('ne se relie pas' if st is None else
                                                  f"dérive médiane {st['median_drift']:.3f}, pire "
                                                  f"{st['worst_drift']:.3f}, rang ρ "
                                                  f"{st['median_rank_correlation']}, "
                                                  f"déliés {st['unlinked']}/{st['repeats']}"))
        if opts['task']:
            obs = [o for o in obs if o['family'][0] == opts['task']]
        served, refused = ui.served_index(obs)
        self.stdout.write(f"\nIndice servi au tirage (version {ui.INDEX_VERSION} ; ancrage figé "
                          f"entier, dérive médiane < {ui.STABILITY_MAX_DRIFT}, aucun tirage délié, "
                          f"corrélation de rangs ≥ {ui.STABILITY_MIN_RANK_CORRELATION}) :")
        for label, found in served.items():
            self.stdout.write(f"   servi : {label} — {len(found['theta'])} modèles, dérive "
                              f"{found['drift']:.2f}")
        for label, why in refused.items():
            self.stdout.write(f"   écarté : {label} — {why}")
            # Sans ancrage figé, ou figé mais incomplet (2026-12-20) : le relevé propose le nouveau.
            if why == 'ancrage non figé' or why.startswith('ancrage figé incomplet'):
                rows = [o for o in obs if ui.family_label(o['family']) == label]
                self.stdout.write("      ancrage proposé (à figer dans une version nouvelle) : "
                                  + ', '.join(ui.family_index(rows)['fit']['anchor']))

    def _characteristics(self, obs, task):
        """Le calibrage des caractéristiques (2026-12-23) : par échelle, la pente de la note sur
        log2 des paramètres totaux, et pour un MoE le R² de chaque exposant des actifs — ce qui a
        fixé `model_quality.MOE_ACTIVE_EXPONENT`."""
        from wama.model_manager.services import model_quality as mq
        rows = mq.characteristics_calibration([o for o in obs if not task or o['family'][0] == task])
        self.stdout.write(f"Calibrage des caractéristiques sur les notes sourcées (exposant retenu "
                          f"des actifs d'un MoE : {mq.MOE_ACTIVE_EXPONENT}) :")
        for r in rows:
            pct = lambda v: '—' if v is None else f'{v:.2f}'  # noqa: E731
            line = (f"   {r['family']} | {r['scale']} : {r['models']} modèles ({r['moe']} MoE), "
                    f"pente {r['slope']:+.3f} par doublement, R² {pct(r['r2_total'])}")
            if r['r2']:
                line += ' ; R² ' + ', '.join(f'k={k:g} {pct(v)}' for k, v in r['r2'].items())
            if r['free_exponent'] is not None:
                line += f" ; exposant libre {r['free_exponent']:+.2f}"
            self.stdout.write(line)
        if not rows:
            self.stdout.write('   aucune échelle assez peuplée de modèles dont le nom publie la taille')
