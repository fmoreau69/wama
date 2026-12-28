r"""Sauvegarde de la base WAMA (pg_dump) + copie vers l'espace de sauvegarde distant.

Pendant : `remote_backup.py` (modèles → \\vrlescot\SAVES\DEEP_LEARNING\MODELS).
Ici, même racine, sous-dossier DB :
    WSL2     → /mnt/shares/SAVES/DEEP_LEARNING/DB
    Windows  → \\vrlescot\SAVES\DEEP_LEARNING\DB

Exemples :
    python manage.py backup_db                  # dump local + copie distante + rotation
    python manage.py backup_db --no-remote      # dump local seulement
    python manage.py backup_db --keep 20        # garde les 20 plus récents de chaque côté
    python manage.py backup_db --dump <nom>     # recopie un dump local déjà fait, sans le refaire
"""
import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

LOCAL_DIR = Path(settings.BASE_DIR) / "backups" / "db"
PREFIX = "wama_db_"
SUFFIX = ".dump"
PARTIAL = ".part"
DUMP_TIMEOUT_S = 3600


def _default_remote_dir() -> str:
    """
    Espace distant des dumps. L'auto-détection WSL/Windows est passée dans la brique
    commune `mirror_sync` le 2026-08-10, quand la sauvegarde des médias en a eu besoin
    à son tour : la convention `DEEP_LEARNING/<domaine>` n'a plus qu'une définition.
    """
    from wama.common.services.mirror_sync import resolve_remote_root
    return resolve_remote_root("DB", env_var="WAMA_DB_BACKUP_PATH")


def _rotate(directory: Path, keep: int) -> list[str]:  # wama:redondance-ok — purge keep-N, mécanique distincte du décalage de logs (rotate_file)
    """
    Supprime les dumps les plus anciens, garde les `keep` plus récents.

    La mécanique est passée dans la brique commune le 2026-08-10, quand la sauvegarde des
    secrets a eu besoin de la même purge : une seule définition pour les deux.
    """
    from wama.common.services.mirror_sync import purge_keep_latest
    return purge_keep_latest(directory, f"{PREFIX}*{SUFFIX}", keep)


class Command(BaseCommand):
    help = "Sauvegarde la base WAMA (pg_dump format custom) et la copie sur l'espace distant."

    #: Lus par la tâche planifiée : le dump de ce passage, et pourquoi sa copie distante manque.
    dump_name = ''
    remote_error = ''

    def add_arguments(self, parser):
        parser.add_argument("--no-remote", action="store_true",
                            help="Ne pas copier vers l'espace de sauvegarde distant")
        parser.add_argument("--remote-dir", default=None,
                            help="Répertoire distant (défaut : WAMA_DB_BACKUP_PATH ou la convention DEEP_LEARNING/DB)")
        parser.add_argument("--keep", type=int, default=10,
                            help="Nombre de sauvegardes à conserver de chaque côté (défaut 10)")
        parser.add_argument("--dump", default="",
                            help="Nom d'un dump local déjà fait : il est recopié, la base n'est pas relue")

    def handle(self, *args, **opts):
        if opts["dump"]:
            local_file = LOCAL_DIR / Path(opts["dump"]).name
            if not local_file.is_file():
                raise CommandError(f"Dump local introuvable : {local_file}")
        else:
            local_file = self._dump(opts["keep"])
        self.dump_name = local_file.name
        if not opts["no_remote"]:
            self._copy_to_remote(local_file, opts)

    def _dump(self, keep) -> Path:
        db = settings.DATABASES["default"]
        if "postgresql" not in db["ENGINE"]:
            raise CommandError(f"Moteur non supporté : {db['ENGINE']} (postgresql attendu)")

        LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        local_file = LOCAL_DIR / f"{PREFIX}{stamp}{SUFFIX}"
        # Sous un nom provisoire jusqu'au bout : coupé ou tué avec son worker, il ne prend pas une place dans
        # la rotation. Ce qu'un dump tué a laissé s'efface au suivant, passé le délai d'un dump.
        partial = local_file.with_name(local_file.name + PARTIAL)
        for left in LOCAL_DIR.glob(f"{PREFIX}*{SUFFIX}{PARTIAL}"):
            if time.time() - left.stat().st_mtime > 2 * DUMP_TIMEOUT_S:
                left.unlink(missing_ok=True)

        # --format=custom : compressé et restaurable sélectivement via pg_restore.
        #
        # ⚠ NE PAS ajouter `--create` : mesuré le 2026-08-10, il n'apporte RIEN ici. C'est
        # `pg_restore --create` (utilisé par `restore_db`) qui fabrique le CREATE DATABASE à
        # partir de l'en-tête de l'archive, et il produit exactement la même instruction avec
        # ou sans le flag au dump — encodage et locale compris, vérifié en générant le SQL des
        # deux archives. J'avais consigné à tort que la base n'était pas recréable sur machine
        # vierge ; elle l'était. Seul le RÔLE manque réellement (objet de niveau CLUSTER,
        # qu'aucun dump de base ne contient) — `restore_db` le détecte et affiche le SQL.
        cmd = [
            "pg_dump", "--format=custom", "--no-owner", "--no-acl",
            "-h", db["HOST"], "-p", str(db["PORT"]), "-U", db["USER"],
            "-d", db["NAME"], "-f", str(partial),
        ]
        env = {**os.environ, "PGPASSWORD": db["PASSWORD"]}

        self.stdout.write(f"Dump de {db['NAME']} → {local_file.name} …")
        try:
            proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=DUMP_TIMEOUT_S)
        except FileNotFoundError:
            raise CommandError("pg_dump introuvable (installer postgresql-client côté exécution)")
        except subprocess.TimeoutExpired:
            partial.unlink(missing_ok=True)
            raise CommandError("pg_dump : délai dépassé (1 h)")

        if proc.returncode != 0:
            partial.unlink(missing_ok=True)
            raise CommandError(f"pg_dump a échoué : {proc.stderr.strip()[:500]}")
        partial.replace(local_file)

        size_mb = local_file.stat().st_size / 1e6
        self.stdout.write(self.style.SUCCESS(f"✓ Dump local : {local_file} ({size_mb:.1f} Mo)"))

        for name in _rotate(LOCAL_DIR, keep):
            self.stdout.write(f"  rotation locale : {name} supprimé")
        return local_file

    def _copy_to_remote(self, local_file, opts):
        remote_dir = Path(opts["remote_dir"] or _default_remote_dir())
        try:
            remote_dir.mkdir(parents=True, exist_ok=True)
            remote_file = remote_dir / local_file.name
            shutil.copy2(local_file, remote_file)
            # Vérification de taille avant de considérer la copie fiable (même garde que offload_file).
            if remote_file.stat().st_size != local_file.stat().st_size:
                remote_file.unlink(missing_ok=True)
                self.remote_error = f"Copie distante incomplète, annulée : {remote_file}"
                raise CommandError(self.remote_error)
        except OSError as exc:
            self.remote_error = f"Copie distante impossible ({remote_dir}) : {exc}"
            self.stderr.write(self.style.WARNING(
                f"⚠ Copie distante impossible ({remote_dir}) : {exc}\n"
                f"  Le dump local reste valide : {local_file}"))
            return

        self.stdout.write(self.style.SUCCESS(f"✓ Copie distante : {remote_file}"))
        for name in _rotate(remote_dir, opts["keep"]):
            self.stdout.write(f"  rotation distante : {name} supprimé")
