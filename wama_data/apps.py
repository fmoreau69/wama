from django.apps import AppConfig


class WamaDataConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'wama_data'
    verbose_name = 'WAMA Data'

    def ready(self):
        """Déclare au substrat ce que le monde Data apporte : ses fonctions et ses REGISTRES.

        C'est le monde qui se déclare, jamais le registre qui va chercher ses producteurs : avant
        ce déport, `common/apps.py` importait les fonctions Data et `load_all()` citait
        `wama_lab.cam_analyzer` en dur — le substrat connaissait deux mondes par leur nom. Même
        geste que `cam_analyzer/apps.py`, qui faisait déjà les choses correctement.

        ⚠ LA MÊME RAISON COMMANDE L'ENREGISTREMENT DES REGISTRES CI-DESSOUS. Les inscrire dans
        `common/registries_builtin.py` aurait été plus court, et aurait fait importer `wama_data`
        par le substrat — exactement le défaut qu'on vient de corriger, réintroduit par la porte
        d'à côté. Un monde POUSSE ses capacités vers le substrat ; le substrat ne tire jamais.
        """
        import logging
        log = logging.getLogger(__name__)
        # Le monde Data se DÉCLARE (route §10.6 point 6.1) : c'est de cette ligne que se déduit
        # le monde de ses fonctions au manifeste — plus d'un `'data'` écrit en dur dans le substrat.
        from wama.common.app_registry import register_app_world
        register_app_world(self.label, 'data')
        try:
            from . import functions  # noqa: F401  (l'import enregistre les FunctionSpec)
        except Exception:
            log.warning('wama_data functions non enregistrées', exc_info=True)
        try:
            self._register_registries()
        except Exception:
            log.warning('wama_data registres non déclarés', exc_info=True)
        try:
            # Une prise peut porter des DONNÉES (2026-12-29, `ROADMAP §32.8`) : ce monde déclare au substrat la
            # sorte de source qu'un poste envoie, et ce que l'assemblage d'une card en fait.
            from wama.common.services.assembly_process import register_data_assembly
            from wama.common.services.live_takes import register_kind

            from .core.live_log import EXTENSION
            from .take_assembly import write_take
            register_kind('data', label='Données', icon='fas fa-wave-square', extensions=(EXTENSION,))
            register_data_assembly(nature='dataset', extension='.wdat', write=write_take)
        except Exception:
            log.warning('wama_data prise de données non déclarée', exc_info=True)
        try:
            # Par où les données des appareils de ce monde arrivent (2026-12-30, `ROADMAP §32.8`).
            from .devices import register as register_devices
            register_devices()
        except Exception:
            log.warning('wama_data périphériques non déclarés', exc_info=True)
        try:
            # La page des trois registres ci-dessus (2026-12-29) : c'est le monde qui déclare la sienne.
            from wama.common.app_registry import register_account_page
            from wama.common.utils.volet import CATALOG_BRICKS
            register_account_page(
                'data_formats', section='wama', label='Formats de données', icon='fa-file-waveform',
                tone='success', access='public', url_name='wama_data:formats_catalog', order=71, centre=CATALOG_BRICKS,
                description="Les fichiers de données que WAMA lit, écrit et exporte (.wdat, .trip, .rec, .csv…)")
        except Exception:
            log.warning('wama_data page des formats non déclarée', exc_info=True)
        try:
            self._register_intake_probe()
        except Exception:
            log.warning('wama_data sonde intake non déclarée', exc_info=True)
        try:
            self._register_media_nature()
        except Exception:
            log.warning('wama_data nature dataset non déclarée', exc_info=True)
        try:
            # Le RELEVÉ DE FOND d'une base (2026-12-24, `WAMA_DATA_WORLD §11.8bis` point 2) : le
            # substrat le met en file quand une card porte la base et le range ; le monde sait la lire.
            from wama.common.utils.file_surveys import register_survey
            from .survey import SURVEY
            register_survey(SURVEY)
        except Exception:
            log.warning('wama_data relevé des bases non déclaré', exc_info=True)
        try:
            # L'outil de l'assistant qui décrit des bases (2026-12-25, `WAMA_DATA_WORLD §13.20`) : la
            # déclaration le NOMME, son module n'est chargé qu'avec le registre des outils.
            from wama.common.utils.tool_declarations import register_tool
            register_tool('wama_data.assistant_tools:describe_databases')
            register_tool('wama_data.assistant_tools:list_data_formats')
            for name in ('find_lsl_streams', 'listen_to_lsl', 'list_acquisition_computers', 'stop_acquisition'):
                register_tool(f'wama_data.assistant_tools:{name}')
        except Exception:
            log.warning('wama_data outils non déclarés', exc_info=True)
        try:
            # Le FICHIER DE TRAVAIL des process ajoutés à une card (`.wdat` transitoire, décision de
            # Fabien du 2026-11-11) : le substrat en décide l'emplacement, le monde Data le format.
            from wama.common.services.function_process import register_work_store
            from .work_file import STORE
            register_work_store(STORE)
        except Exception:
            log.warning('wama_data fichier de travail non déclaré', exc_info=True)
        try:
            # Les SOUS-FONCTIONS de l'étape commune de fusion (« Meilleure version », 2026-12-21) :
            # le substrat choisit par type de donnée, le monde Data sait fusionner — un texte
            # horodaté par vote, passage par passage.
            from wama.common.catalog.data_types import DataType
            from wama.common.services.fusion_process import register_fusion
            from .functions.fusion.versions import vote_timed_text
            register_fusion(DataType.SEGMENTS, 'vote', vote_timed_text)
        except Exception:
            log.warning('wama_data fusion de versions non déclarée', exc_info=True)

        try:
            # Les gestes nocturnes du monde (2026-12-25) : nommés ici, importés par le seul harnais.
            from wama.common.services.nightly_tests import add_registrar
            add_registrar('wama_data.nightly_scenarios:register_scenarios')
        except Exception:
            log.warning('wama_data scénarios nocturnes non déclarés', exc_info=True)

    # ──────────────────────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _register_intake_probe():
        """Le monde Data se déclare à l'intake de l'assistant (même sens que les registres :
        le monde POUSSE, le substrat ne cite jamais `wama_data` — `common/utils/intake.py`).
        Sans cette sonde, un `.trip`/`.wdat` déposé serait classé `document` et rien de plus."""
        from wama.common.utils.intake import register_intake_probe

        def _probe(path):
            from .sources import reader_for
            reader = reader_for(path)
            if reader is None:
                return None
            return {'world': 'data', 'reader': reader.format,
                    'extensions': sorted(reader.extensions)}

        register_intake_probe('data_sources', _probe)

    # ──────────────────────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _register_media_nature():
        """Le monde Data POSSÈDE la nature `dataset` (arbitrage `text`/taxonomie, 2026-08-30) :
        il pousse les extensions de ses lecteurs marqués `nature='dataset'` (trip/wdat/rec) au
        substrat — même sens que la sonde ci-dessus, le substrat ne cite jamais `wama_data`.
        Les lecteurs OPPORTUNISTES (tabular : .csv/.txt/.xlsx) n'ont PAS la marque : ils savent
        lire ces fichiers sans les posséder — un .csv reste un `document` côté Médias."""
        from wama.common.app_registry import register_category_extensions
        from .sources import READERS
        register_category_extensions('dataset', sorted(
            {e for r in READERS.values() if getattr(r, 'nature', None) == 'dataset'
             for e in r.extensions}))

    # ──────────────────────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _register_registries():
        """Les trois CAPACITÉS AGRÉGATIVES du monde Data rejoignent le registre des registres.

        Doctrine : `WAMA_DATA_WORLD.md §9quinquies` — la MÉTHODE (importer, exporter) est
        universelle et s'écrit une fois ; les TYPES qu'elle sait traiter sont une capacité qui
        s'AGRÈGE, comme on ajoute un modèle IA. Une capacité qui s'agrège doit être visible et
        comptable, donc elle entre ici. Une seule page les montre (`formats.py`, 2026-12-29).
        """
        from .formats import container_entries, export_entries, reader_entries
        page = 'wama_data:formats_catalog'
        from wama.common.registries import (REDECLARATION, SYSTEM, RefreshResult, Registry,
                                            register)

        # ── Lecteurs d'entrée (Importer + Connector : ils partagent le même registre) ─────────
        def _count_readers() -> int:
            from .sources import READERS
            return len(READERS)

        def _refresh_readers() -> RefreshResult:
            from . import sources
            return _recharger_greffons(sources, sources.READERS, sources.reader_modules(),
                                       'lecture')

        register(Registry(
            key='data_readers', label="Formats d'entrée (WAMA Data)", nature=REDECLARATION,
            source="`wama_data/sources/` — un lecteur par format, inscrit à l'import",
            refresh=_refresh_readers, count=_count_readers, entries=reader_entries, url_name=page,
            doc='docs/construction/mondes/WAMA_DATA_WORLD.md §6.6, §9quinquies',
            provenance=SYSTEM,
            description="Recharge les lecteurs de sources. Ajouter un format d'import ou de "
                        "connexion = déposer un lecteur, jamais éditer le moteur — l'Importer et "
                        "le Connector partagent ce registre.",
        ))

        # ── Formats de sortie (Exporter) ─────────────────────────────────────────────────────
        def _count_formats() -> int:
            from .core.export import FORMATS
            return len(FORMATS)

        register(Registry(
            key='data_export_formats', label='Formats de sortie (WAMA Data)', nature=REDECLARATION,
            source="`wama_data/core/export.py` — `register_format()`, plus les écrivains "
                   "fournis par les adaptateurs",
            count=_count_formats, entries=export_entries, url_name=page,
            refresh=lambda: _refresh_formats(),
            provenance=SYSTEM,
            doc='docs/construction/mondes/WAMA_DATA_WORLD.md §9ter.6 C, §9quinquies',
            description="Formats que l'Exporter sait NOMMER, et parmi eux ceux qu'il sait "
                        "ÉCRIRE — l'écart entre les deux est la dette, et elle est mesurée.",
        ))

        # ── Schémas de CONTENEUR (l'écrivain) ────────────────────────────────────────────────
        def _count_containers() -> int:
            from .containers import SCHEMAS
            return len(SCHEMAS)

        def _refresh_containers() -> RefreshResult:
            from . import containers
            return _recharger_greffons(containers, containers.SCHEMAS,
                                       containers.schema_modules(), 'schéma')

        register(Registry(
            key='data_containers', label='Schémas de conteneur (WAMA Data)', nature=REDECLARATION,
            source="`wama_data/containers/` — un schéma par format de sortie, inscrit à l'import",
            refresh=_refresh_containers, count=_count_containers, entries=container_entries, url_name=page,
            provenance=SYSTEM,
            doc='docs/construction/mondes/WAMA_DATA_WORLD.md §9quater.2 (D3), §9quinquies',
            description="Conteneurs que WAMA Data sait ÉCRIRE : `.wdat` natif et `.trip` pour la "
                        "compatibilité BIND. Un moteur, N schémas — ajouter un format = déposer "
                        "un module, jamais éditer le moteur (G1).",
        ))


def _recharger_greffons(paquet, registre: dict, naming, quoi: str):
    """Re-déclare les greffons d'un paquet en RECHARGEANT ses modules. Purge, ou restauration.

    ⚠ TROIS PIÈGES, tous rencontrés d'abord par le rafraîchisseur de fonctions — on reprend sa
    séquence au lieu de la redécouvrir :

      ① `importlib.reload(paquet)` NE SUFFIT PAS et vide même le registre : l'amorçage du paquet
         ré-importe des modules DÉJÀ en cache, donc un no-op. On rechargerait un registre neuf que
         personne ne remplirait.
      ② `register_reader()` / `register_schema()` LÈVENT sur doublon — recharger sans purger
         échouerait au premier module.
      ③ Sans `invalidate_caches()`, un fichier CRÉÉ pendant que le serveur tourne reste invisible :
         le chercheur de modules garde en cache le listing du répertoire.

    D'où : instantané → purge → rechargement → RESTAURATION intégrale si quoi que ce soit casse.
    Un registre à moitié rechargé serait pire que pas de rechargement.

    ⚠ FACTORISÉ LE 2026-08-24, à l'arrivée du registre des conteneurs. Le corps était écrit pour
    les lecteurs ; le second usage l'aurait recopié à l'identique, à trois identifiants près. La
    liste des modules est passée en paramètre plutôt que devinée : sa découverte a **un seul
    domicile**, dans le paquet concerné (garde-fou G1), et ce serait la redécouvrir ici que de la
    recalculer.
    """
    import importlib

    from wama.common.registries import RefreshResult as Result

    importlib.invalidate_caches()
    before = dict(registre)
    registre.clear()
    try:
        for name in naming:
            importlib.reload(importlib.import_module(f'{paquet.__name__}.{name}'))
    except Exception as e:
        registre.clear()
        registre.update(before)
        return Result(ok=False, total=len(before),
                        messages=(f"rechargement abandonné, registre restauré : {e}",))
    after = set(registre)
    return Result(ok=True, added=len(after - set(before)),
                    removed=len(set(before) - after), updated=len(after & set(before)),
                    total=len(after), messages=(f"{len(naming)} module(s) de {quoi} rechargé(s)",))


def _refresh_formats():
    """Ré-importe l'adaptateur d'export : c'est lui qui peut FOURNIR les écrivains des formats
    déclarés sans écrivain (`xlsx`, `mat`).

    ⚠ On ne purge PAS `FORMATS` ici, contrairement aux lecteurs — et la différence n'est pas une
    inattention. `register_format()` est IDEMPOTENT par extension (le dernier inscrit gagne,
    précisément pour qu'un adaptateur puisse compléter un format déclaré sans écrivain), là où
    `register_reader()` lève sur doublon. La purge n'est nécessaire que quand le ré-enregistrement
    échouerait ; l'appliquer ici perdrait les formats natifs du cœur, que rien ne réenregistrerait.
    """
    import importlib

    from wama.common.registries import RefreshResult as Result

    from .core.export import FORMATS, writable_formats
    avant_total, avant_ecrivables = len(FORMATS), set(writable_formats())
    importlib.invalidate_caches()
    try:
        from .functions.io import export as adaptateur
        importlib.reload(adaptateur)
    except Exception as e:
        return Result(ok=False, total=len(FORMATS),
                        messages=(f"adaptateur d'export non rechargé : {e}",))
    apres_ecrivables = set(writable_formats())
    return Result(
        ok=True, added=len(FORMATS) - avant_total,
        removed=0, updated=len(apres_ecrivables - avant_ecrivables), total=len(FORMATS),
        messages=(f"{len(apres_ecrivables)}/{len(FORMATS)} format(s) réellement écrivable(s)",))
