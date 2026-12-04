"""Le stockage des médias : celui de Django, qui ne donne jamais à un fichier neuf l'adresse d'une entrée
que WAMA ne garde plus que dans le dossier connecté de l'utilisateur (`services/light_inputs.py`,
2026-12-04). Le disque dit ce nom libre ; la card qui le désigne y lirait le fichier d'un autre.

C'est ICI que la règle vaut pour tout champ fichier et tout `get_available_name`, sans une ligne par app ;
les noms choisis sans le stockage la demandent à `media_paths.name_in_use`."""
from django.core.files.storage import FileSystemStorage


class MediaStorage(FileSystemStorage):

    def is_name_available(self, name, max_length=None):
        if not super().is_name_available(name, max_length=max_length):
            return False
        from wama.common.services.light_inputs import name_taken
        return not name_taken(name)
