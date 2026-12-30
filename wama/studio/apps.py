from django.apps import AppConfig


class StudioConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'wama.studio'
    verbose_name = 'Studio - Méta-app (orchestration de pipelines)'

    def ready(self):
        # Scénario nocturne `output` (pipeline réel de bout en bout) — même motif que
        # l'enhancer : DÉCLARÉ, joué au premier usage du registre (`add_registrar`, 2026-10-20 —
        # il importe `generic_runner`, qui dérive les ports de chaque app à l'import : 7,5 s).
        from wama.common.services.nightly_tests import add_registrar
        add_registrar('wama.studio.nightly_scenarios:register_scenarios')
        # Le studio se DÉCLARE : son monde (`transverse`, décision n°9 de la route §10.6) et sa
        # page — c'est cette déclaration que lisent le menu, `/apps/`, le journal et le calendrier.
        from wama.common.app_registry import register_surface
        register_surface('studio', world='transverse', label='Studio', url_name='studio:index',
                         icon='fa-diagram-project', color='#fb923c', order=10,
                         description='Orchestration de pipelines : reliez les apps sur un canvas '
                                     '(sorties → entrées) pour composer des chaînes de traitement.')
        # Les exécutions de pipelines entrent au journal et au calendrier (WAMA_MEMORY §9bis.1).
        from wama.common.services.journal import enregistrer_source
        from .models import StudioRun
        enregistrer_source('studio', StudioRun)
        # Une exécution est un élément SUIVI (2026-11-06) : sa barre sous la réponse de l'assistant
        # qui l'a lancée, sa fin racontée dans ce fil, son avancement au calendrier.
        from wama.common.services.job_families import JobFamily, register
        register(JobFamily(key='studio', model='wama.studio.models.StudioRun',
                           row='wama.studio.services.run_progress.job_row',
                           status_tool='get_studio_run_status', status_arg='run_id',
                           tools=('run_studio_pipeline',)))
        # La page du registre `pipelines` (2026-12-08) — dans Mon atelier, à côté des Fonctions :
        # ce qu'un compte compose, partage ou retire. `access='account'` : la vue est
        # `login_required`, l'accès au Studio se lit du chemin (`refused_app`).
        from wama.common.app_registry import register_account_page
        from wama.common.utils.volet import CATALOG_INTRO_FIRST
        register_account_page('pipelines', section='workshop', label='Pipelines',
                              icon='fa-diagram-project', color='#fb923c', access='account',
                              url_name='studio:pipelines_catalog', order=11, centre=CATALOG_INTRO_FIRST,
                              description="Les pipelines déclarés par les apps et ceux enregistrés au "
                                          "Studio : les ouvrir, les partager, les retirer.")
