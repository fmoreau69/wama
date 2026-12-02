"""
FileManager models - Track user files and folders.
"""
import os
from django.db import models
from django.contrib.auth.models import User

from wama.common.utils.secret_crypto import EncryptedTextField


def user_directory_path(instance, filename):
    """Generate upload path: users/{user_id}/temp/{filename}"""
    return f'users/{instance.user.id}/temp/{filename}'


class UserFile(models.Model):
    """
    Represents a file uploaded by a user via the file manager.
    Files from other apps (enhancer, anonymizer, etc.) are not stored here,
    but can be browsed through the virtual file system.
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='files')
    file = models.FileField(max_length=500, upload_to=user_directory_path)
    original_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100, blank=True, default='')
    file_size = models.BigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    # Optional: parent folder for organization
    folder = models.CharField(max_length=500, blank=True, default='')

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'User File'
        verbose_name_plural = 'User Files'

    def __str__(self):
        return f"{self.original_name} ({self.user.username})"

    def get_filename(self):
        """Return the filename without path."""
        return os.path.basename(self.file.name) if self.file else ''

    def delete(self, *args, **kwargs):
        """Delete file from storage when model is deleted.

        ⚠ Depuis le 2026-09-23, jamais si une card (ou tout autre modèle) désigne encore ce
        fichier : cette ligne n'est que l'INDEX du dossier temporaire, et une card peut pointer
        dessus. Sans cette garde, retirer l'entrée d'index détruisait l'entrée d'une card.
        """
        if self.file:
            from wama.common.utils.queue_duplication import delete_file_unless_shared
            delete_file_unless_shared(self, 'file')
        super().delete(*args, **kwargs)


class MountedFolder(models.Model):
    """
    A server-side folder mounted into the FileManager tree.
    Allows browsing local paths without importing files.
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='mounted_folders')
    name = models.CharField(max_length=100, help_text='Nom affiché dans l\'arbre')
    local_path = models.CharField(max_length=1000, help_text='Chemin absolu sur le serveur (Linux après montage CIFS)')
    smb_config = models.JSONField(
        null=True, blank=True,
        help_text='Config SMB pour remontage automatique : {server, share, subpath, username, domain, guest}'
    )
    # Dossier DISTANT monté par rclone (Nextcloud, WebDAV… — `remote_mounts.py`, 2026-10-10) :
    # {type, url, vendor, user}. Nullable : la ligne écrite par le code en service reste valide.
    remote_config = models.JSONField(
        null=True, blank=True,
        help_text='Stockage distant monté par rclone : {type, url, vendor, user}'
    )
    # Le mot de passe d'application, CHIFFRÉ au repos — c'est lui qui permet le remontage au
    # redémarrage, que le SMB n'a pas (mot de passe jamais gardé).
    remote_secret = EncryptedTextField(blank=True, default='', db_default='')
    # Déposer les sorties d'une card AUPRÈS de son fichier d'entrée (2026-12-02, demande de Fabien ;
    # `common/services/output_placement.py`). Opt-in. Défaut en BASE : le code en service, qui ne
    # connaît pas la colonne, continue d'écrire.
    place_outputs = models.BooleanField(
        default=False, db_default=False,
        help_text="Déposer une copie des résultats à côté des fichiers d'entrée de ce dossier")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} → {self.local_path} ({self.user.username})"

    @property
    def virtual_prefix(self):
        return f'mounts/{self.id}'
