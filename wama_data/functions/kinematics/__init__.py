"""kinematics/ — vitesse / accélération / TTC / collision / extrapolation / lissage / trous /
association des pistes."""
from .gap_fill import hermite_gap  # noqa: F401
from .extrapolation import extrapolate_speed_accel, extrapolate_kalman  # noqa: F401
from .collision import collision_detection  # noqa: F401
from .rts_smoother import kalman_rts_cv  # noqa: F401
from .signal_lag import estimate_lag  # noqa: F401
from . import static_fusion  # noqa: F401  (auto-enregistre la FunctionSpec)
from .static_fusion import long_exposure_groups  # noqa: F401
from . import twin_tracks  # noqa: F401  (auto-enregistre la FunctionSpec)
from .twin_tracks import trajectory_twins  # noqa: F401
from . import parked_twins  # noqa: F401  (auto-enregistre la FunctionSpec)
from .parked_twins import parked_twin_groups  # noqa: F401
from . import parked_rows  # noqa: F401  (auto-enregistre la FunctionSpec)
from .parked_rows import row_headings  # noqa: F401
from .track_association import (  # noqa: F401
    claims_distinct_box, dominant_family, duplicate_chain_merges, one_to_one_stitches,
    piece_continuations)
