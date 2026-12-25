"""
WAMA Memory Cleaner - Automatic memory cleanup service.

Provides automatic cleanup of:
- Idle models (not used for N seconds)
- GPU cache
- Python garbage collection
- Aggressive cleanup when memory is critical
"""

import gc
import logging
import threading
import time
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from datetime import datetime

from wama.model_manager.services.memory_monitor import RAM_CRITICAL_PERCENT, RAM_HIGH_PERCENT

logger = logging.getLogger(__name__)


def _torch():
    """`torch`, importé À L'USAGE (2026-12-16) — None s'il n'est pas installé. Importé au niveau
    module, il coûtait ~60 s au premier affichage de chaque worker web : les vues du model manager
    se chargent avec la carte des URL. Le geste qui vide le cache GPU le paie désormais seul."""
    try:
        import torch
    except ImportError:
        return None
    return torch


@dataclass
class CleanupResult:
    """Result of a cleanup operation."""
    success: bool
    models_unloaded: List[str]
    memory_freed_mb: float
    gc_collected: int
    gpu_cache_cleared: bool
    ram_before_percent: float
    ram_after_percent: float
    timestamp: datetime

    def to_dict(self) -> Dict:
        return {
            'success': self.success,
            'models_unloaded': self.models_unloaded,
            'memory_freed_mb': self.memory_freed_mb,
            'gc_collected': self.gc_collected,
            'gpu_cache_cleared': self.gpu_cache_cleared,
            'ram_before_percent': self.ram_before_percent,
            'ram_after_percent': self.ram_after_percent,
            'timestamp': self.timestamp.isoformat(),
        }


class WAMAMemoryCleaner:
    """
    Automatic memory cleaner for WAMA.

    Features:
    - Background thread for periodic cleanup
    - Idle model detection and unloading
    - GPU cache clearing
    - Aggressive cleanup when memory is critical
    - Manual cleanup triggers
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        """Singleton pattern."""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        # Configuration
        self.check_interval = 60  # Check every 60 seconds
        self.idle_threshold = 300  # 5 minutes idle before cleanup
        self.ram_warning_threshold = RAM_HIGH_PERCENT
        self.ram_critical_threshold = RAM_CRITICAL_PERCENT  # Aggressive cleanup
        self.gpu_warning_threshold = 85.0
        self.gpu_critical_threshold = 95.0

        # State
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._cleanup_history: List[CleanupResult] = []
        self._max_history = 50
        self._last_cleanup_time = 0

        self._initialized = True

    def configure(
        self,
        check_interval: int = None,
        idle_threshold: int = None,
        ram_warning_threshold: float = None,
        ram_critical_threshold: float = None,
    ):
        """
        Configure the cleaner.

        Args:
            check_interval: Seconds between checks
            idle_threshold: Seconds before model is considered idle
            ram_warning_threshold: RAM % for warning
            ram_critical_threshold: RAM % for aggressive cleanup
        """
        if check_interval is not None:
            self.check_interval = check_interval
        if idle_threshold is not None:
            self.idle_threshold = idle_threshold
        if ram_warning_threshold is not None:
            self.ram_warning_threshold = ram_warning_threshold
        if ram_critical_threshold is not None:
            self.ram_critical_threshold = ram_critical_threshold

    def start(self):
        """Start the background cleanup thread."""
        if self._running:
            logger.warning("Memory cleaner already running")
            return

        self._running = True
        self._thread = threading.Thread(target=self._cleanup_loop, daemon=True)
        self._thread.start()

        logger.info(
            f"🧹 Memory Cleaner started "
            f"(check: {self.check_interval}s, idle: {self.idle_threshold}s, "
            f"RAM threshold: {self.ram_critical_threshold}%)"
        )

    def stop(self):
        """Stop the background cleanup thread."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None
        logger.info("Memory Cleaner stopped")

    def is_running(self) -> bool:
        """Check if cleaner is running."""
        return self._running

    def _cleanup_loop(self):
        """Background cleanup loop."""
        while self._running:
            try:
                self._check_and_clean()
            except Exception as e:
                logger.error(f"Error in memory cleaner loop: {e}")

            time.sleep(self.check_interval)

    def _check_and_clean(self):
        """Check memory status and clean if necessary."""
        from .memory_monitor import WAMAMemoryMonitor

        monitor = WAMAMemoryMonitor()
        ram = monitor.get_ram_usage()
        gpus = monitor.get_gpu_usage()

        # Check RAM
        if ram.percent > self.ram_critical_threshold:
            logger.warning(f"⚠️ RAM critical: {ram.percent:.1f}% - Aggressive cleanup")
            self.aggressive_cleanup()
            return

        if ram.percent > self.ram_warning_threshold:
            logger.info(f"RAM warning: {ram.percent:.1f}% - Cleaning idle models")
            self.cleanup_idle_models()
            return

        # Check GPU
        for gpu in gpus:
            if gpu.utilization_percent > self.gpu_critical_threshold:
                logger.warning(f"⚠️ GPU {gpu.device} VRAM critical: {gpu.utilization_percent:.1f}%")
                self.clear_gpu_cache()
                return

        # Normal check - clean idle models periodically
        current_time = time.time()
        if current_time - self._last_cleanup_time > self.idle_threshold:
            self.cleanup_idle_models(quiet=True)
            self._last_cleanup_time = current_time

    def cleanup_idle_models(self, quiet: bool = False, everywhere: bool = False) -> CleanupResult:
        """
        Unload models that have been idle.

        Args:
            quiet: Don't log if nothing to clean
            everywhere: a HUMAN gesture (the page's button, the assistant) — unload in every
                process through the tenants' channel (`_unload_model`); the cleaner's own loop
                and the in-worker callers keep to their process (never an unload by default)

        Returns:
            CleanupResult with details
        """
        from wama.common.services.resource_governor import idle_models as idle_partages

        from .memory_monitor import WAMAMemoryMonitor

        monitor = WAMAMemoryMonitor()

        ram_before = monitor.get_ram_usage()
        models_unloaded = []
        memory_freed = 0

        inactifs = idle_partages(self.idle_threshold)

        if not inactifs and not quiet:
            logger.info("No idle models to clean")

        for model_info in inactifs:
            if self._unload_model(model_info['model_key'], everywhere=everywhere):
                models_unloaded.append(model_info['model_key'])
                memory_freed += model_info['vram_gb'] * 1024

        # Run garbage collection
        gc_collected = gc.collect()

        ram_after = monitor.get_ram_usage()

        result = CleanupResult(
            success=True,
            models_unloaded=models_unloaded,
            memory_freed_mb=memory_freed,
            gc_collected=gc_collected,
            gpu_cache_cleared=False,
            ram_before_percent=ram_before.percent,
            ram_after_percent=ram_after.percent,
            timestamp=datetime.now(),
        )

        self._add_to_history(result)

        if models_unloaded:
            logger.info(
                f"🧹 Cleaned {len(models_unloaded)} idle models, "
                f"freed ~{memory_freed:.1f} MB, "
                f"RAM: {ram_before.percent:.1f}% → {ram_after.percent:.1f}%"
            )

        return result

    def aggressive_cleanup(self, everywhere: bool = False) -> CleanupResult:
        """
        Aggressive cleanup - unload all idle models and clear caches.

        Args:
            everywhere: a HUMAN gesture — see `cleanup_idle_models`.

        Returns:
            CleanupResult with details
        """
        from wama.common.services.resource_governor import (
            idle_models as idle_partages, resident_models,
        )

        from .memory_monitor import WAMAMemoryMonitor

        logger.info("🔥 AGGRESSIVE CLEANUP STARTED")

        monitor = WAMAMemoryMonitor()

        ram_before = monitor.get_ram_usage()
        models_unloaded = []
        memory_freed = 0

        # 1. Décharger TOUS les modèles résidents, même utilisés à l'instant (seuil 0).
        #    `resident_models()` en secours : un modèle dont le détenteur n'expose pas de
        #    clé catalogue (sous-processus) n'apparaît pas dans `idle_models()`, alors que
        #    le mode agressif doit justement tout rendre.
        poids = resident_models()
        for model_info in idle_partages(idle_threshold_s=0):
            cle = model_info['model_key']
            if self._unload_model(cle, everywhere=everywhere):
                models_unloaded.append(cle)
                memory_freed += poids.get(cle, model_info['vram_gb']) * 1024

        # 2. Force garbage collection multiple times
        gc_collected = 0
        for _ in range(3):
            gc_collected += gc.collect()

        # 3. Clear GPU cache
        gpu_cleared = self.clear_gpu_cache()

        # 4. Clear Python internal caches
        try:
            import linecache
            linecache.clearcache()
        except:
            pass

        try:
            import importlib
            importlib.invalidate_caches()
        except:
            pass

        ram_after = monitor.get_ram_usage()

        result = CleanupResult(
            success=True,
            models_unloaded=models_unloaded,
            memory_freed_mb=memory_freed,
            gc_collected=gc_collected,
            gpu_cache_cleared=gpu_cleared,
            ram_before_percent=ram_before.percent,
            ram_after_percent=ram_after.percent,
            timestamp=datetime.now(),
        )

        self._add_to_history(result)

        logger.info(
            f"✅ Aggressive cleanup done: "
            f"{len(models_unloaded)} models unloaded, "
            f"~{memory_freed:.1f} MB freed, "
            f"GC: {gc_collected} objects, "
            f"RAM: {ram_before.percent:.1f}% → {ram_after.percent:.1f}%"
        )

        return result

    def _unload_model(self, model_id: str, everywhere: bool = False) -> bool:
        """
        Décharge les modèles résidents de l'app portée par `model_id` (`<app>:<modèle>`).

        `everywhere` (2026-11-09) : le geste HUMAIN — boutons « Clean Idle » et « Aggressive »,
        outil `free_memory` de l'assistant — passe par le canal des tenants
        (`resource_governor.unload_resident`, celui du bouton « Décharger » depuis le 03/11) : depuis
        gunicorn, ces deux boutons ne déchargeaient AUCUN modèle d'un worker. Les appelants
        automatiques (la boucle du nettoyeur, `nightly_tests`, `cam_analyzer`) restent dans leur
        process : décharger les modèles des autres sans accord est exclu (décision B1, 2026-09-20).

        Passait par `WAMAMemoryTracker` : callback d'unload puis `unregister_model()`. Le
        registre étant toujours vide, le callback valait toujours None et la méthode
        renvoyait **True sans rien décharger** — un succès mensonger, donc indétectable.
        On délègue au seul registre d'unloaders qui existe (`_VRAM_UNLOADERS`, alimenté
        automatiquement par `BaseModelBackend`), qui dit `False` quand il n'a rien à faire.

        ⚠ PORTÉE : le déchargement est **in-process**. Appelée DEPUIS un worker
        (`nightly_tests`, `cam_analyzer`), elle décharge réellement ; depuis gunicorn, elle
        n'atteint pas un modèle d'un autre process. Le bouton du model manager passe, lui, par
        le canal des tenants (`resource_governor.unload_resident`, 2026-11-03).

        Returns:
            True if successfully unloaded
        """
        try:
            if everywhere:
                from wama.common.services.resource_governor import unload_resident
                unloaded, message = unload_resident(model_id)
                logger.info(f"  {'🗑️' if unloaded else '⏸'} {message}")
                return unloaded

            from .memory_manager import MemoryManager

            if MemoryManager.unload_model(model_id):
                logger.info(f"  🗑️ Unloaded: {model_id}")
                return True
            return False

        except Exception as e:
            logger.error(f"Failed to unload {model_id}: {e}")
            return False

    def clear_gpu_cache(self) -> bool:
        """
        Clear GPU VRAM cache.

        Returns:
            True if GPU cache was cleared
        """
        torch = _torch()
        if torch is None or not torch.cuda.is_available():
            return False

        try:
            from wama.common.services.resource_governor import release_cached_vram
            release_cached_vram()
            logger.info("🎮 GPU cache cleared")
            return True

        except Exception as e:
            logger.error(f"Failed to clear GPU cache: {e}")
            return False

    def force_gc(self) -> int:
        """
        Force Python garbage collection.

        Returns:
            Number of objects collected
        """
        collected = 0
        for _ in range(3):
            collected += gc.collect()
        logger.info(f"♻️ GC collected {collected} objects")
        return collected

    def unload_specific_model(self, model_id: str) -> bool:
        """
        Manually unload a specific model.

        Args:
            model_id: clé catalogue `<app>:<modèle>` (cf. `resident_models()`)

        Returns:
            True if successfully unloaded
        """
        from wama.common.services.resource_governor import resident_models

        if model_id not in resident_models():
            logger.warning(f"Model not resident: {model_id}")
            return False

        success = self._unload_model(model_id)

        if success:
            gc.collect()
            torch = _torch()
            if torch is not None and torch.cuda.is_available():
                torch.cuda.empty_cache()

        return success

    def _add_to_history(self, result: CleanupResult):
        """Add cleanup result to history."""
        self._cleanup_history.append(result)
        if len(self._cleanup_history) > self._max_history:
            self._cleanup_history = self._cleanup_history[-self._max_history:]

    def get_history(self, limit: int = 10) -> List[Dict]:
        """Get cleanup history."""
        return [r.to_dict() for r in self._cleanup_history[-limit:]]

    def get_status(self) -> Dict[str, Any]:
        """Get cleaner status."""
        return {
            'running': self._running,
            'check_interval': self.check_interval,
            'idle_threshold': self.idle_threshold,
            'ram_warning_threshold': self.ram_warning_threshold,
            'ram_critical_threshold': self.ram_critical_threshold,
            'gpu_warning_threshold': self.gpu_warning_threshold,
            'gpu_critical_threshold': self.gpu_critical_threshold,
            'cleanup_count': len(self._cleanup_history),
            'last_cleanup': self._cleanup_history[-1].to_dict() if self._cleanup_history else None,
        }


# Global instance management
def get_memory_cleaner() -> WAMAMemoryCleaner:
    """Get the global memory cleaner instance."""
    return WAMAMemoryCleaner()


def start_memory_cleaner(
    check_interval: int = 60,
    idle_threshold: int = 300,
    ram_critical_threshold: float = RAM_CRITICAL_PERCENT,
):
    """
    Start the global memory cleaner.

    Args:
        check_interval: Seconds between checks
        idle_threshold: Seconds before model is considered idle
        ram_critical_threshold: RAM % for aggressive cleanup
    """
    cleaner = get_memory_cleaner()
    cleaner.configure(
        check_interval=check_interval,
        idle_threshold=idle_threshold,
        ram_critical_threshold=ram_critical_threshold,
    )
    cleaner.start()
    return cleaner


def stop_memory_cleaner():
    """Stop the global memory cleaner."""
    cleaner = get_memory_cleaner()
    cleaner.stop()
