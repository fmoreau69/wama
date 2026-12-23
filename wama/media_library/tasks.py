"""Tâches de fond de la médiathèque."""
from celery import shared_task


@shared_task(name='media_library.add_connected_file')
def add_connected_file_task(user_id, asset_type, source, fields):
    """Copie dans la médiathèque un fichier de dossier connecté (`services.add_connected_in_background`,
    décision de Fabien du 2026-12-23 : en tâche de fond, comme la copie au partage — une vidéo de
    plusieurs Go ne tient pas une requête). Copie de fichier, jamais la file GPU : file `default`
    (`CELERY_TASK_DEFAULT_QUEUE`) ; la personne est prévenue de la fin."""
    from .services import add_connected_in_background
    return add_connected_in_background(user_id, asset_type, source, fields)
