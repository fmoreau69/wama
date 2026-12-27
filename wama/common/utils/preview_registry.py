"""
WAMA Common - Preview Registry

A registry pattern that allows apps to register their models for unified preview functionality.
Each app registers its model with an adapter function that extracts preview data.
"""

import os
import mimetypes
import logging
from typing import Dict, Callable, Any, Optional, Type
from django.db import models

logger = logging.getLogger(__name__)


class PreviewRegistry:
    """
    Central registry for preview adapters.

    Usage:
        # In app's apps.py ready() method:
        PreviewRegistry.register(
            app_name='anonymizer',
            model_class=Media,
            adapter=lambda instance, request: {
                'name': os.path.basename(instance.file.name),
                'url': request.build_absolute_uri(instance.file.url),
                ...
            }
        )
    """

    _registry: Dict[str, Dict[str, Any]] = {}

    @classmethod
    def register(cls, app_name: str, model_class: Type[models.Model],
                 adapter: Callable[[models.Model, Any], Dict[str, Any]],
                 file_field: str = 'input_file',
                 user_field: str = 'user'):
        """
        Register a model for preview.

        Args:
            app_name: Unique identifier for the app (e.g., 'anonymizer', 'describer')
            model_class: The Django model class
            adapter: Function that takes (instance, request) and returns preview data dict
            file_field: Name of the FileField containing the input file
            user_field: Name of the field containing the user (for permission checks)

        The adapter function should return a dict with:
            - name: str - filename
            - url: str - absolute URL to the file
            - mime_type: str - MIME type (e.g., 'video/mp4')
            - duration: str (optional) - duration display
            - resolution: str (optional) - resolution display
            - properties: str (optional) - additional properties

        Les faces ENTRE Entrée et Sortie ne se déclarent plus ici : ce sont les PROCESS du
        pipeline de la card (`preview_utils._process_faces`, 2026-10-12).
        """
        cls._registry[app_name] = {
            'model': model_class,
            'adapter': adapter,
            'file_field': file_field,
            'user_field': user_field,
        }
        from wama.common.utils.queue_duplication import follow_deletions
        follow_deletions(model_class)            # une card effacée, par quelque chemin que ce soit, emporte ses traces
        logger.debug(f"Registered preview adapter for {app_name}: {model_class.__name__}")

    @classmethod
    def _entry(cls, app_name: str) -> Optional[Dict[str, Any]]:
        """L'inscription d'une clé. L'ANCIENNE clé d'un domaine (`audio_enhancer`) ne se relit
        plus depuis le 2026-12-24 (étape ⑧ de D1-D6) : les adresses et les partages enregistrés
        ont été réalignés le 15/12, la base n'en porte plus aucune."""
        return cls._registry.get(app_name)

    @classmethod
    def get(cls, app_name: str) -> Optional[Dict[str, Any]]:
        """Get registration info for an app."""
        return cls._entry(app_name)

    @classmethod
    def get_model(cls, app_name: str) -> Optional[Type[models.Model]]:
        """Get the model class for an app."""
        reg = cls._entry(app_name)
        return reg['model'] if reg else None

    @classmethod
    def get_preview_data(cls, app_name: str, instance: models.Model, request) -> Dict[str, Any]:
        """
        Get preview data for an instance using the registered adapter.

        Args:
            app_name: The app identifier
            instance: The model instance
            request: The HTTP request (for building absolute URLs)

        Returns:
            Dict with preview data

        Raises:
            ValueError: If app is not registered
        """
        reg = cls._entry(app_name)
        if not reg:
            raise ValueError(f"App '{app_name}' not registered for preview")

        return reg['adapter'](instance, request)


    @classmethod
    def is_registered(cls, app_name: str) -> bool:
        """Check if an app is registered."""
        return cls._entry(app_name) is not None

    @classmethod
    def list_registered(cls) -> list:
        """List all registered app names."""
        return list(cls._registry.keys())

    @classmethod
    def key_of(cls, model_class, prefer: str = '') -> str:
        """La clé d'aperçu dont `model_class` est le modèle — `prefer` d'abord s'il le désigne ;
        '' sans aucune (une page d'édition sur un modèle sans aperçu)."""
        if prefer and cls.get_model(prefer) is model_class:
            return prefer
        return next((key for key, reg in cls._registry.items() if reg.get('model') is model_class), '')

    @classmethod
    def check_permission(cls, app_name: str, instance: models.Model, user) -> bool:
        """
        Check if user has permission to view the instance.

        Le propriétaire, le staff — et, pour un modèle partageable (`ScopedVisibility`), quiconque
        peut le LISTER (`scoping.listable_by` : partagé avec lui, sauf le compte anonyme).
        """
        reg = cls._entry(app_name)
        if not reg:
            return False

        # Une card REÇUE (2026-10-02) : la file du destinataire la montre, son aperçu doit suivre —
        # sinon la vignette du résultat sort en 403 (mesuré sur le converter par le geste
        # `common.received_card_visible`). Lecture seule : l'aperçu ne modifie rien. La règle
        # vit dans `scoping.can_view` depuis le 2026-10-20, partagée avec le détail commun.
        from wama.common.utils.scoping import can_view
        return can_view(instance, user, reg.get('user_field', 'user'))


# Utility functions for creating adapters

def create_simple_adapter(file_field: str = 'input_file',
                          duration_field: str = None,
                          width_field: str = None,
                          height_field: str = None,
                          properties_field: str = None):
    """
    Create a simple adapter function for common model patterns.

    Args:
        file_field: Name of the FileField
        duration_field: Optional name of duration field
        width_field: Optional name of width field
        height_field: Optional name of height field
        properties_field: Optional name of properties field

    Returns:
        An adapter function suitable for PreviewRegistry.register()
    """
    def adapter(instance, request):
        # `file_field=None` : l'app n'a pas de média d'ENTRÉE à décrire (le composer part d'une
        # consigne) — ses faces viennent de la spec de détail (`preview_utils._input_preview`).
        # Le fichier se lit comme une valeur de la spec (`detail_registry.spec_value`, 2026-11-25) :
        # un champ, un PORT (lu au lecteur commun, `port_fields`), ou une LISTE dont le premier non
        # vide — l'avatar de l'avatarizer, photo OU objet 3D, passé dans la table des entrées.
        from .detail_registry import spec_value
        file = spec_value(instance, file_field) if file_field else None
        if not file:
            return {'error': 'No file available'}

        # Get file path safely
        try:
            file_path = file.path
            from .mime_utils import guess_mime_type
            mime_type = guess_mime_type(file_path)
        except Exception:
            file_path = None
            mime_type = 'application/octet-stream'

        data = {
            'name': os.path.basename(file.name) if file.name else 'unknown',
            'url': request.build_absolute_uri(file.url),
            'mime_type': mime_type or 'application/octet-stream',
        }

        # Add optional fields
        if duration_field:
            duration = getattr(instance, duration_field, None)
            if duration:
                data['duration'] = str(duration)

        if width_field and height_field:
            width = getattr(instance, width_field, None)
            height = getattr(instance, height_field, None)
            if width and height:
                data['resolution'] = f"{width}x{height}"

        if properties_field:
            props = getattr(instance, properties_field, None)
            if props:
                data['properties'] = str(props)

        return data

    return adapter
