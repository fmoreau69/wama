"""Les ENTRÉES du tracking 360°, préparées dans l'ordre où elles dépendent les unes des autres : la trace de la
navette filtrée, puis le plan de sol des caméras (qui lit cette trace), puis les mesures apprises d'un calcul
précédent (qui ne valent que sous ce plan de sol).

Sorti de `tasks._run_global_tracking` le 2026-12-29, mot pour mot : la passe et les essais de bascules
(`utils.flag_campaign`) préparent le calcul par CE chemin — un essai qui l'aurait recopié aurait fini par
mesurer autre chose que ce que la chaîne fait."""
import logging

logger = logging.getLogger(__name__)


def prepare_tracking_inputs(session, features_seen, say):
    """Prépare `session` (config et résumé) pour un calcul du tracking. `features_seen` = les bascules de ce
    calcul (`features.compute_snapshot`), `say(message)` = la console. Rend (ce sous quoi les mesures apprises
    valent, {mesure: 'learn' | 'kept' | 'outdated'}, les mesures écartées)."""
    # ⚑ auto_ground_calib (étape 2a) : si la bascule est ON et la calib absente,
    # l'estimer AVANT le tracking (depuis distance_m + stationnés d'un run précédent)
    # pour que le tracker place les objets par projection sol dès ce run.
    try:
        from .features import effective as _feff0
        _ff0 = _feff0(session)
        # ⚑ shuttle_filter (2026-09-05) : filtrer la trace NAVETTE AVANT tout — c'est le
        # levier le plus en amont : la calib sol, le tracker, les ancres et TTC/PET lisent
        # tous la pose via `effective_gps_track`. CALCUL stocké (rejouable), la bascule ne
        # fait que choisir à la lecture. Ligne A/B en console : le chiffre qui tranche.
        if _ff0.get('shuttle_filter', False):
            try:
                from .ego_pose import compute_shuttle_filter
                _sfr = compute_shuttle_filter(session)
                if _sfr.get('filtered'):
                    say(f"Filtre navette (⚑ shuttle_filter, Kalman+RTS) : déplacement RMS "
                        f"brut→filtré {_sfr['displacement_rms_m']} m, écart de cap médian "
                        f"{_sfr['heading_delta_median_deg']}°, cap tenu "
                        f"{(_sfr['heading_held_ratio'] or 0) * 100:.0f} % — appliqué au "
                        f"positionnement de ce run.")
                else:
                    say(f"Filtre navette : non appliqué ({_sfr.get('reason', 'inconnu')}).")
            except Exception:
                logger.warning('compute_shuttle_filter failed (non-blocking)', exc_info=True)
        # ⚑ auto_ground_calib OU ⚑ depth_estimation déclenchent la calib sol : la première par
        # recherche homographique, la seconde par profondeur monoculaire (Depth Pro). SOURCE
        # voulue : profondeur > homographie > aucune (pinhole).
        _desired = 'depth' if _ff0.get('depth_estimation', False) \
            else ('homographie' if _ff0.get('auto_ground_calib', False) else None)
        _src = 'profondeur' if _desired == 'depth' else 'homographie'
        _gc = (session.config or {}).get('ground_calib') or {}
        # Recalculer si AUCUNE calib OU si la source stockée diffère de la voulue : basculer
        # ⚑ depth_estimation sur une session déjà calibrée en homographie (ou l'inverse) doit
        # remplacer la calib, sinon la bascule reste INERTE (verrou identifié 2026-08-05).
        # … ou si la GÉOMÉTRIE de caméra a changé depuis (distorsion, champ, orientation — 2026-10-07) :
        # basculer ⚑ measured_lens_distortion gardait des tangages estimés pour l'ancienne distorsion.
        # ⚑ stable_ground_calib (2026-12-23) : un repli de la profondeur sur l'homographie ne recalibre
        # plus à chaque tracking — seul un changement de source voulue le fait.
        from .homography_estimator import (ground_calib_refresh_needed, stale_calibrations,
                                           store_ground_calib)
        _stale = stale_calibrations(session) if (_desired and _gc) else []
        _need_calib = ground_calib_refresh_needed(_gc, _desired, _stale,
                                                  keep_fallbacks=_ff0.get('stable_ground_calib', False))
        if _need_calib:
            _rep = store_ground_calib(session)
            _ok = [p for p, v in _rep.items() if not v.get('skipped')]
            say(f"Calibration sol auto ({_src}) : "
                f"{', '.join(_ok) or 'aucune caméra fiable'} "
                + (f"— refaite : géométrie changée ({', '.join(_stale)}) " if _stale else '')
                + "(angle estimé — voir ⚑ Calibration sol auto / ⚑ Profondeur)")
    except Exception:
        logger.warning('store_ground_calib failed (non-blocking)', exc_info=True)
    # ⚑ stable_learned_measures (2026-12-28) : les deux mesures que chaque tracking apprend pour le
    # suivant sont gardées tant que la calibration sous laquelle elles ont été apprises est en service ;
    # sinon écartées. En mémoire seulement : si ce calcul échoue, la config en base n'a pas bougé.
    from .homography_estimator import (LEARNED_MEASURES, learned_measures_basis, learned_measures_states,
                                       reference_rule, without_outdated_measures)
    _basis = learned_measures_basis(session)
    _measure_states = learned_measures_states(
        session.config, _basis, keep=features_seen.get('stable_learned_measures', False),
        rule=reference_rule(features_seen), tuned=features_seen.get('offset_pitch_calib', False))
    _outdated = {k: session.config[k] for k in LEARNED_MEASURES if _measure_states[k] == 'outdated'}
    if _outdated:
        session.config = without_outdated_measures(session.config, _measure_states)
        names = {'offset_pitch': "inclinaison par l'écartement des garés", 'range_bias': 'courbes de distance'}
        say(f"Mesures apprises écartées ({', '.join(names[k] for k in _outdated)}) : la calibration des caméras, "
            "le relief du sol ou le choix de la caméra de référence a changé depuis. Ce calcul les réapprend, le "
            "suivant les appliquera.")
    return _basis, _measure_states, _outdated
