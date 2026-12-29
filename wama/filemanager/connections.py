"""Les DOSSIERS connectés, dans « Mes connexions » (`accounts/connections.py`).

Lecture de la BASE seule : ni `ensure_mounted` ni test du point de montage — un partage mort y
bloquerait la page. Le démontage et le dépôt des résultats sont les routes de l'explorateur, et
« connecter » ouvre SA fenêtre (l'ajout `folder`, `common/additions.py`) : aucun second formulaire.
"""
from django.urls import reverse


def folder_rows(user) -> list:
    from wama.accounts.connections import row

    from .models import MountedFolder
    from .remote_mounts import STORAGE_TYPES, storage_type
    rows = []
    for mount in MountedFolder.objects.filter(user=user):
        remote, smb = mount.remote_config or {}, mount.smb_config or {}
        config = remote or smb
        storage = storage_type(remote.get('type') or ('smb' if smb else ''))
        share = '\\'.join(p for p in (config.get('server'), config.get('share')) if p)
        rows.append(row(
            mount.pk, kind=_short(storage) if storage else 'Dossier du serveur', label=mount.name,
            state='connected', icon=storage.icon if storage else 'fas fa-folder',
            description='Vos fichiers restent à leur place : WAMA les lit sans les copier.',
            since=mount.created_at,
            facts=(('Adresse', config.get('url') or (f'\\\\{share}' if share else '')
                    or ('' if storage else mount.local_path)),
                   ('Sous-dossier', config.get('subpath')),
                   ('Compte', config.get('account') or config.get('user') or config.get('username'))),
            gesture={'delete_url': reverse('filemanager:api_mount_delete', args=[mount.pk]),
                     'outputs_url': reverse('filemanager:api_mount_place_outputs', args=[mount.pk]),
                     'place_outputs': mount.place_outputs}))
    rows.append(row(
        'new', kind='Dossier', label='Connecter un dossier', state='available', icon='fas fa-plug',
        description='Un dossier distant ou réseau, lu à sa place : '
                    + ', '.join(_short(s) for s in STORAGE_TYPES
                                if not s.oauth or _offered(s)) + '.',
        gesture={'mounts_url': reverse('filemanager:api_mounts')}))
    return rows


def _short(storage) -> str:
    """Le libellé d'un type, sans la consigne de saisie que porte la fenêtre de connexion."""
    return storage.label.split(' — ')[0]


def _offered(storage) -> bool:
    from wama.common.utils import oauth_client
    return oauth_client.is_offered(storage.oauth)
