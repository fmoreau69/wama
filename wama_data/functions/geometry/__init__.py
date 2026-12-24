"""geometry/ — placement monde, projections, formes spatiales, métriques de placement."""
from .shapes import (box_iou, box_centre_inside, shape_centre, rect_intersect_sat,  # noqa: F401
                     point_traj_to_shape)
from . import placement_metrics  # noqa: F401  (auto-enregistre la FunctionSpec)
from .placement_metrics import track_position_spread, placement_spread  # noqa: F401
from . import depth_geometry  # noqa: F401  (auto-enregistre les FunctionSpec profondeur)
from .depth_geometry import (deproject_depth, fit_plane_ransac, plane_pitch_height,  # noqa: F401
                             ground_plane_from_depth, contact_depth)
from . import ego_rotation  # noqa: F401  (auto-enregistre la FunctionSpec)
from .ego_rotation import (estimate_ego_rotation, ego_rotation as ego_rotation_frame,  # noqa: F401
                           yaw_disagreement)
from . import known_motion_yaw  # noqa: F401  (auto-enregistre la FunctionSpec)
from .known_motion_yaw import fit_mount_yaw  # noqa: F401
from . import lens_distortion  # noqa: F401  (auto-enregistre la FunctionSpec)
from .lens_distortion import plumb_line_distortion  # noqa: F401
from . import landmark_alignment  # noqa: F401  (auto-enregistre la FunctionSpec)
from .landmark_alignment import along_alignment, abeam_offsets, along_slopes, along_track_error  # noqa: F401
from . import landmark_visibility  # noqa: F401  (auto-enregistre la FunctionSpec)
from .landmark_visibility import landmark_view_spans  # noqa: F401
from . import object_dimensions  # noqa: F401  (auto-enregistre la FunctionSpec)
from .object_dimensions import object_height_scales, held_out_agreement  # noqa: F401
