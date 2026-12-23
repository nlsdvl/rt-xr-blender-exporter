import logging

from ..compat import gltf2_io_extensions
from ..com.MPEG_anchor import MPEG_ANCHOR, TRACKABLE_TYPE_IDS, PLANE_CONSTRAINT_IDS, ALIGNMENT_IDS
from ..blender.ui.markers import XRMarkerFactory

log = logging.getLogger(__name__)


def _get_trackable_dict(blender_node):
    xr_anchor = blender_node.xr_anchor
    trackable_type = xr_anchor.trackable_type
    r = {"type": TRACKABLE_TYPE_IDS[trackable_type]}
    if trackable_type == "TRACKABLE_CONTROLLER":
        r["path"] = xr_anchor.trackable_controller
    elif trackable_type == "TRACKABLE_PLANE":
        r["geometricConstraint"] = PLANE_CONSTRAINT_IDS[xr_anchor.trackable_plane]
    elif trackable_type == "TRACKABLE_MARKER_2D":
        marker = XRMarkerFactory.get(xr_anchor.trackable_marker_node_name)
        if marker is None:
            raise ValueError(f"{blender_node.name}: XR marker '{xr_anchor.trackable_marker_node_name}' not found")
        # node name, replaced with the node index once all nodes are gathered
        r["markerNode"] = marker.name
    elif trackable_type == "TRACKABLE_MARKER_GEO":
        r["coordinates"] = [*xr_anchor.trackable_marker_geo]
    elif trackable_type == "TRACKABLE_APPLICATION":
        r["id"] = xr_anchor.trackable_id
    return r


def _get_anchor_dict(trackable_ext, blender_node):
    xr_anchor = blender_node.xr_anchor
    r = {
        "trackable": trackable_ext,
        "requiresAnchoring": xr_anchor.requiresAnchoring
    }
    if sum(xr_anchor.minimumRequiredSpace) > 0.0:
        r["minimumRequiredSpace"] = [*xr_anchor.minimumRequiredSpace]
    if xr_anchor.aligned in ALIGNMENT_IDS:
        r["aligned"] = ALIGNMENT_IDS[xr_anchor.aligned]
    # OPTIONAL, not yet implemented in player:
    # - actions
    # - light
    return r


def get_node_anchor_extension(blender_node):
    if blender_node.xr_anchor.trackable_type == "TRACKABLE_MARKER_3D":
        log.warning(f"{blender_node.name}: 3D marker anchoring is not supported, anchor not exported")
        return None

    # identical trackables are merged by the glTF exporter when added to the root extension
    trackable_ext = gltf2_io_extensions.ChildOfRootExtension(
        name=MPEG_ANCHOR,
        path=["trackables"],
        extension=_get_trackable_dict(blender_node)
    )
    anchor_ext = gltf2_io_extensions.ChildOfRootExtension(
        name=MPEG_ANCHOR,
        path=["anchors"],
        extension=_get_anchor_dict(trackable_ext, blender_node)
    )
    return gltf2_io_extensions.Extension(
        name=MPEG_ANCHOR,
        extension={"anchor": anchor_ext}
    )
