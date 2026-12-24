from django.apps import AppConfig


class FilemanagerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'wama.filemanager'
    verbose_name = 'File Manager'

    def ready(self):
        # Outil gardé par la politique d'accès depuis le 2026-10-13 (décision de Fabien) — un
        # VOLET, sans page : il se déclare en outil sans page ; ses routes (`/filemanager/…`) se
        # résolvent par leur 1er segment, comme toute app.
        from wama.common.app_registry import register_pageless_tool
        register_pageless_tool('filemanager', world='transverse', label='Gestionnaire de fichiers',
                               icon='fa-folder-tree', probe='/filemanager/api/tree/',
                               description="Le volet de vos dossiers : imports, envois vers les apps.")
        # Ses dossiers connectés, dans « Mes connexions ».
        from wama.accounts.connections import register_family

        from .connections import folder_rows
        register_family('folder', label='Dossier distant', order=20, rows=folder_rows,
                        app='filemanager')
        # Ce qu'on fait d'un accès accordé à un stockage (Google Drive, OneDrive) : on le monte.
        from wama.common.utils.oauth_client import register_purpose

        from .remote_mounts import oauth_access

        def granted(*args):
            from .views import storage_granted      # les vues ne se chargent pas au démarrage
            return storage_granted(*args)
        register_purpose('storage', access_of=oauth_access, granted=granted)
