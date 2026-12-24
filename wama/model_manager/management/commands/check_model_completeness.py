"""
Fiche de COMPLÉTUDE des modèles INSTALLÉS — ce que le catalogue ne sait pas encore d'eux (l'axe
`quality_unknown` compte aussi les distants ouverts, tirables sans être installés).

    python manage.py check_model_completeness           # carte des trous
    python manage.py check_model_completeness --json
    python manage.py check_model_completeness --yolo    # déplie la famille YOLO

Raison d'être (2026-09-03, 🔚 point d'entrée de l'instance bancs/prospection du 02/09) :
« vérifier les informations de l'ENSEMBLE des modèles installés — tâche, licence, VRAM
déclarée vs mesurée, backend présent — pour lister les TROUS ». Personne ne le faisait.
La chaîne de contrôle existante s'arrête juste avant :

  - `verify_models`            : catalogue ↔ disque (téléchargé ou non) — l'EXISTENCE ;
  - `check_model_taxonomy`     : types/sources/TÂCHES all_rows déclarés — le VOCABULAIRE ;
  - `check_model_declarations` : tags écrits en dur ↔ catalogue — les RENVOIS ;
  - **la complétude par modèle installé : PERSONNE.** Un modèle peut être sur le disque,
    catalogué, de taxonomie juste, et rester inutilisable faute de licence connue, de VRAM
    crédible ou de backend — sans que rien ne le dise.

⚠ La TÂCHE n'est PAS revérifiée ici : `check_model_taxonomy` en est propriétaire (il la
confronte à l'énumération déclarée, ce qu'un simple test de présence ne ferait pas). Un
second contrôle de la même chose finirait par en contredire un autre. Ce report la
rappelle en une ligne et renvoie.

⚠⚠ LE VERDICT DE BACKEND EST VENV-DÉPENDANT — mesuré le 2026-09-03. Depuis le raffinement
`missing_packages()` de l'inventaire (commit be6085da : « l'inventaire n'annonce que
l'EXÉCUTABLE »), `known_engines()` ne rend que les engines dont le runtime pip est présent
DANS LE VENV COURANT. Le même appel a rendu `kokoro-onnx` MANQUANT depuis venv_win et
PRÉSENT depuis venv_linux — sur le même catalogue, à la même seconde. Le runtime qui fait
foi est **venv_linux** (les workers y tournent). D'où l'en-tête qui nomme le venv : un
report de grisage sans son venv ne veut rien dire. *Même famille que
`manifest_export --check`, dont le corpus est extrait par `importlib.metadata`.*

⚠ CE CONTRÔLE NE GARDE RIEN (exit 0 toujours). Aucun de ses constats n'est « interdit » :
un backend écrit dont le runtime attend un GO humain est un état LÉGITIME (Qwen3-TTS), une
VRAM estimée est un plancher honnête en attendant un banc. Un gate rouge en permanence
finit par être relu comme la normale — le défaut exact que `/reprise` documente sur son
attendu de suite de tests. C'est une CARTE DE DETTE, comme `WAMA_MECANISMES` ; elle se lit,
elle ne bloque pas.
"""
import json

from django.core.management.base import BaseCommand


def is_yolo(m):
    return 'yolo' in f"{m.model_key or ''} {m.name or ''}".lower()


class Command(BaseCommand):
    help = ("Carte des informations manquantes sur les modèles installés (licence, VRAM, backend, "
            "qualité inconnue des modèles tirables).")

    def add_arguments(self, parser):
        parser.add_argument('--json', action='store_true', help="Sortie JSON brute.")
        parser.add_argument('--yolo', action='store_true',
                            help="Déplie la famille YOLO (repliée par défaut : ~47 rows de "
                                 "même forme, déclarées en famille).")

    def handle(self, *args, **options):
        import sys
        from wama.model_manager.models import AIModel
        from wama.common.backends.manager import backend_missing, known_engines

        qs = AIModel.objects.filter(is_downloaded=True, is_proposed=False).order_by('model_key')
        all_rows = list(qs)
        yolo = [m for m in all_rows if is_yolo(m)]
        rows = all_rows if options['yolo'] else [m for m in all_rows if not is_yolo(m)]

        engines = sorted(known_engines())
        report = {
            'venv': sys.prefix,
            'engines_inventoried': engines,
            'installed_count': len(all_rows),
            'yolo_folded': 0 if options['yolo'] else len(yolo),
            'axes': {},
        }

        license_missing, vram_missing, vram_never_measured, vram_under_declared = [], [], [], []
        backend_unserved, backend_out_of_scope = [], []
        task_missing = []
        # Les deux axes du POIDS PAR COMPOSANT (2026-09-20, question de Fabien : « les pics ne
        # devraient-ils pas venir du catalogue ? »). Un test unitaire épingle la FONCTION avec des
        # chiffres fixes — c'est sa place, sinon il mesurerait la base et casserait dès qu'un
        # modèle est désinstallé. Ce qui manquait est un contrôle des DONNÉES, et il a son
        # domicile ici : une carte des rows à regarder, pas un verdict.
        weights_missing, peak_under_declared = [], []
        # L'ANATOMIE confrontée au dépôt (2026-11-06) : la même règle que l'installation et la
        # validation d'une proposition (`model_installer.anatomy_gaps`). Une ligne déjà installée
        # par une anatomie incomplète a des fichiers en moins, que son moteur irait tirer seul ;
        # le Hub est lu (une requête par ligne à anatomie), un Hub muet se dit à part.
        from wama.model_manager.services.model_installer import (
            anatomy_error, anatomy_gaps, anatomy_inventory)
        # Toutes les lignes, YOLO comprises : le repli de la famille est un confort de lecture, il
        # ne cache pas une anatomie fausse.
        anatomy_incomplete, anatomy_unread, anatomy_why = [], [], {}
        for m in all_rows:
            if any(isinstance(c, dict) and c.get('pattern')
                   for c in (m.composition or {}).get('components') or []):
                inventory = anatomy_inventory(m)
                problem = anatomy_error(anatomy_gaps(inventory, m.composition)) if inventory else ''
                if inventory is None:
                    anatomy_unread.append(m)
                elif problem:
                    anatomy_incomplete.append(m)
                    anatomy_why[m.model_key] = problem

        for m in rows:
            if not (m.license or '').strip():
                license_missing.append(m)
            # Empreinte MESURÉE au chargement, rendue au catalogue depuis le 2026-09-14
            # (`extra_info['vram_measured']`) — distincte de `vram_gb`, déclarée ou estimée. Lue
            # par l'accesseur commun (`memory_manager.measured_vram_gb`, 2026-11-13).
            from wama.model_manager.services.memory_manager import measured_vram_gb
            measured_max = measured_vram_gb(m) or 0.0
            if not m.vram_gb:
                vram_missing.append(m)
            elif (m.extra_info or {}).get('vram_estimated') and not measured_max:
                vram_never_measured.append(m)
            # Une mesure au-delà du déclaré : le cas du 29/07 (Qwen-Image, 16 Go déclarés, 38,1
            # alloués — le kernel panic). Carte, pas verdict : à regarder, pas à corriger d'office.
            if m.vram_gb and measured_max > max(m.vram_gb * 1.25, m.vram_gb + 1.0):
                vram_under_declared.append(m)
            if not (m.capabilities or {}).get('task'):
                task_missing.append(m)

            # Poids PAR COMPOSANT (`extra_info['weights']`, posé par `persist_weights` depuis les
            # fichiers du snapshot) : c'est le rang « source » de la cascade d'empreinte. Sans
            # lui, les deux pics de la décision A n'existent pas pour cette ligne.
            weights = (m.extra_info or {}).get('weights') or {}
            largest = float(weights.get('largest_gb') or 0)
            if not weights.get('total_gb'):
                weights_missing.append(m)
            # MÊME seuil et MÊME esprit que `vram_under_declared` juste au-dessus, mais depuis la
            # SOURCE au lieu de la MESURE : si le PLUS PETIT des deux pics (le plus gros composant,
            # celui du déchargement) dépasse déjà la VRAM déclarée, la déclaration est fausse quelle
            # que soit la stratégie. Mesuré le 20/09 : hunyuan-image-2.1 déclare 16 Go pour un
            # transformer de 32,5 — et le garde de cohérence de l'imager ne pouvait pas le voir,
            # puisqu'il compare deux TABLES entre elles, jamais aux fichiers.
            elif m.vram_gb and largest > max(m.vram_gb * 1.25, m.vram_gb + 1.0):
                peak_under_declared.append(m)

            engine = ((m.composition or {}).get('runtime') or {}).get('engine') or ''
            if m.backend_ref or (engine and not backend_missing(m)):
                continue
            (backend_unserved if engine else backend_out_of_scope).append(m)

        axes = (
            ('license_missing', license_missing,
             "licence inconnue — bloque toute décision de diffusion (LICENSING.md)"),
            ('vram_missing', vram_missing,
             "aucune VRAM déclarée — le modèle échappe à la sélection VRAM-aware"),
            ('vram_never_measured', vram_never_measured,
             "VRAM ESTIMÉE des poids, jamais mesurée — plancher en attente d'un banc"),
            ('vram_under_declared', vram_under_declared,
             "empreinte MESURÉE au chargement au-delà de la VRAM déclarée — le tirage lit la "
             "déclarée : à revoir (cas du 29/07, Qwen-Image 16 déclarés / 38,1 alloués)"),
            ('weights_missing', weights_missing,
             "aucun poids PAR COMPOSANT relevé sur ses fichiers — le rang « source » de la "
             "cascade manque, donc les deux pics (somme / plus gros composant) n'existent pas "
             "pour cette ligne et l'empreinte retombe sur la valeur déclarée"),
            ('peak_under_declared', peak_under_declared,
             "le PLUS PETIT des deux pics (plus gros composant, celui du déchargement) dépasse "
             "déjà la VRAM déclarée — la déclaration est fausse quelle que soit la stratégie "
             "(cas hunyuan-image-2.1 : 16 Go déclarés, transformer de 32,5)"),
            ('anatomy_incomplete', anatomy_incomplete,
             "anatomie qui laisse des poids du dépôt sans composant, sans règle de variante et sans "
             "exclusion déclarée — l'installation par cette anatomie est REFUSÉE, et une ligne déjà "
             "installée ainsi a des fichiers en moins (cas ACE-Step, 2026-11-06)"),
            ('anatomy_unread', anatomy_unread,
             "anatomie non confrontée : le Hub n'a pas répondu — relancer"),
            ('backend_unserved', backend_unserved,
             "moteur DÉCLARÉ qu'aucun inventaire ne sert → grisé, exclu du tirage auto"),
            ('backend_out_of_scope', backend_out_of_scope,
             "ni moteur déclaré ni app qui le porte → aucune route d'exécution : GRISÉ dans "
             "les selects et exclu du tirage depuis le 2026-09-29 (la permissivité ne tenait "
             "qu'à un compte périmé). Remède : déclarer `composition.runtime.engine` (rôle "
             "`model`), puis écrire le backend si le moteur n'en a pas (marche B2)"),
        )
        # La QUALITÉ INCONNUE (2026-12-24, décision de Fabien : « tous les modèles qui rentrent dans
        # WAMA doivent avoir un minimum d'informations tirées pour pouvoir les comparer ») : un modèle
        # TIRABLE qu'aucun étage de la cascade ne note — ni mesure WAMA, ni indice unifié, ni banc
        # tiers, ni a priori (`quality_facts.strongest_signal`, la lecture de la fiche de qualité).
        # Ni placé ni comparé, il n'est borné que par l'hypothèse des modèles sans note
        # (`model_selector.unrated_verdicts`) : cas mesuré, BLIP tiré pour la légende d'image sans
        # rien qui le compare à Gemma 4 31B. Les distants ouverts comptent : ils sont tirables.
        from wama.model_manager.models import EXECUTION_LOCAL
        from wama.model_manager.services.quality_facts import internal_readings, strongest_signal
        remote = list(AIModel.objects.filter(is_available=True, is_proposed=False)
                      .exclude(execution=EXECUTION_LOCAL).order_by('model_key'))
        # Tirable comme le sélecteur l'entend, hors compte : un local grisé faute de backend n'est
        # jamais tiré (`backend_missing`, la règle des selects) ; un distant compte dès qu'il est
        # ouvert au catalogue — l'admission par compte (`cloud_keys`) n'a pas de sens sans compte.
        drawable = [m for m in all_rows if m.is_available and m.execution == EXECUTION_LOCAL
                    and not backend_missing(m)] + remote
        internal = internal_readings([m.model_key for m in drawable])
        quality_unknown = [m for m in drawable
                           if strongest_signal(m, internal.get(m.model_key) or []) == 'none']
        axes += (
            ('quality_unknown', quality_unknown,
             "TIRABLE (local servi par un backend, ou distant ouvert au catalogue — avant l'admission "
             "par compte) sans aucune information de qualité à aucun étage de la cascade (mesure WAMA, "
             "indice unifié, banc tiers, a priori) — ni placé ni comparé, seulement borné par "
             "l'hypothèse des modèles sans note. Remède : un a priori déclaré, un banc apparié, ou "
             "une mesure d'entrée (WAMA_QUALITE §0 ③)"),
        )
        for key, items, _ in axes:
            report['axes'][key] = [m.model_key for m in items]
        report['task_missing'] = [m.model_key for m in task_missing]
        report['anatomy_why'] = anatomy_why

        if options['json']:
            self.stdout.write(json.dumps(report, indent=2, ensure_ascii=False))
            return

        self.stdout.write("=" * 78)
        self.stdout.write(f"COMPLÉTUDE DES MODÈLES INSTALLÉS — {len(rows)} ligne(s)")
        if not options['yolo'] and yolo:
            self.stdout.write(f"  (+ {len(yolo)} YOLO repliées — `--yolo` pour les déplier)")
        self.stdout.write(f"  venv     : {sys.prefix}")
        self.stdout.write(f"  engines  : {', '.join(engines) or '(aucun inventaire enregistré)'}")
        self.stdout.write("  ⚠ le verdict de backend suit le VENV (cf. docstring) — "
                          "venv_linux fait foi.")
        self.stdout.write("=" * 78)

        for key, items, pourquoi in axes:
            if not items:
                self.stdout.write(self.style.SUCCESS(f"\n✓ {key} : aucun"))
                continue
            style = self.style.ERROR if key == 'backend_out_of_scope' else self.style.WARNING
            self.stdout.write(style(f"\n⚠ {key} : {len(items)}"))
            self.stdout.write(f"    {pourquoi}")
            for m in items:
                engine = ((m.composition or {}).get('runtime') or {}).get('engine') or '-'
                self.stdout.write(
                    f"      {m.model_key:<58} vram={m.vram_gb or 0:<6} "
                    f"lic={(m.license or '-')[:22]:<22} moteur={engine}")
                if m.model_key in anatomy_why and key == 'anatomy_incomplete':
                    self.stdout.write(f"          {anatomy_why[m.model_key]}")

        if task_missing:
            self.stdout.write(self.style.WARNING(
                f"\n⚠ sans tâche : {len(task_missing)} — "
                f"{', '.join(m.model_key for m in task_missing)}"))
        self.stdout.write("    (la tâche appartient à `check_model_taxonomy` — rappel, "
                          "pas un second contrôle)")

        self.stdout.write("\nCarte de dette, pas un gate : exit 0 quoi qu'il arrive "
                          "(cf. docstring).")
