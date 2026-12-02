"""Route AUDIO de l'enhancer — contrat commun « fichier » (cf. `ROUTES`).

Le modèle porte son moteur : la route reçoit la CLÉ du modèle résolu et passe par la porte de la
tâche (`wama/common/backends/audio_enhancement_base.restore_audio`), que le transcriber et le
converter empruntent aussi. Aucun moteur n'est nommé ici (2026-12-02 ; jusque-là
`run_audio_enhancement` choisissait entre deux moteurs écrits en dur, et tout autre modèle
`audio-enhance` aurait été exécuté par Resemble).
"""
import os


def enhance_audio(input_path: str, output_path: str, output_format=None, options=None,
                  progress_callback=None, kept=None) -> str:
    """Restauration d'un son. Options : `model` (la clé de catalogue du modèle résolu), puis les
    réglages de l'élément par leur nom (`mode`, `denoising_strength`, `quality`) — le moteur du
    modèle reçoit ceux qu'il nomme. `kept` : les plages gardées de la card (sa coupe) — seules
    elles sont restaurées, bout à bout. Écrit un WAV dans `output_path` ; rend ce chemin."""
    from wama.common.backends.audio_enhancement_base import restore_audio
    from wama.common.utils.auto_model import is_auto
    settings = {name: value for name, value in dict(options or {}).items() if value is not None}
    model = str(settings.pop('model', '') or '')
    # TRANSITION jusqu'à la relance de WAMA (2026-12-02) : la glu EN SERVICE (workers démarrés
    # avant ce portage) passe encore l'identifiant du moteur sous `engine`, et importe cette route
    # à la demande, donc le fichier de l'arbre. Il se lit dans l'espace de l'enhancer, comme la
    # colonne d'un élément d'avant la route F4b. À RETIRER après la relance.
    legacy = str(settings.pop('engine', '') or '')
    if not model and legacy and not is_auto(legacy):
        from wama.common.utils.model_keys import catalog_key
        model = catalog_key(legacy, 'enhancer')
    if not model or is_auto(model):
        raise ValueError("Aucun modèle audio dans les options (`model`) — la glu résout "
                         "« auto » AVANT d'appeler la route.")
    restore_audio(model, input_path, output_path, progress_callback=progress_callback,
                  kept=kept, **settings)
    if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
        raise FileNotFoundError(f"Output audio file not created at {output_path}")
    return output_path
