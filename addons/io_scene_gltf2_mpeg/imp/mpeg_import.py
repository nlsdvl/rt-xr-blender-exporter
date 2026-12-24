# Copyright (c) 2026 Nils Duval - MotionSpell
# Licensed under the License terms and conditions for use, reproduction,
# and distribution of 5GMAG software (the “License”).
# You may not use this file except in compliance with the License.
# You may obtain a copy of the License at https://www.5g-mag.com/license .
# Unless required by applicable law or agreed to in writing, software distributed under the License is
# distributed on an “AS IS” BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and limitations under the License.

"""
Imports the MPEG_* extensions written by the exporter back into Blender:
- MPEG_texture_video: the image texture node gets the video as a movie image
- MPEG_audio_spatial: nodes with an audio source become speakers playing the audio media
- MPEG_anchor: anchored nodes get their XR anchoring configured, 2D marker nodes are restored as XR markers
"""

import os
from urllib.parse import unquote

import bpy

from ..compat import gltf2_io_extensions
from ..com.MPEG_anchor import MPEG_ANCHOR, TRACKABLE_TYPE_IDS, PLANE_CONSTRAINT_IDS, ALIGNMENT_IDS, reverse
from ..com.MPEG_audio_spatial import Attenuation
from ..blender.ui.markers import XRMarkerType

MPEG_MEDIA = "MPEG_media"
MPEG_BUFFER_CIRCULAR = "MPEG_buffer_circular"
MPEG_ACCESSOR_TIMED = "MPEG_accessor_timed"
MPEG_TEXTURE_VIDEO = "MPEG_texture_video"
MPEG_AUDIO_SPATIAL = "MPEG_audio_spatial"

MPEG_EXTENSIONS = (
    MPEG_MEDIA,
    MPEG_BUFFER_CIRCULAR,
    MPEG_ACCESSOR_TIMED,
    MPEG_TEXTURE_VIDEO,
    MPEG_AUDIO_SPATIAL,
    MPEG_ANCHOR,
)

TRACKABLE_TYPES = reverse(TRACKABLE_TYPE_IDS)
PLANE_CONSTRAINTS = reverse(PLANE_CONSTRAINT_IDS)
ALIGNMENTS = reverse(ALIGNMENT_IDS)

AUDIO_DISTANCE_MODELS = {
    Attenuation.noAttenuation.value: 'NONE',
    Attenuation.inverseDistance.value: 'INVERSE_CLAMPED',
    Attenuation.linearDistance.value: 'LINEAR_CLAMPED',
    Attenuation.exponentialDistance.value: 'EXPONENTIAL_CLAMPED',
}


def _ext(gltf_property, name):
    extensions = getattr(gltf_property, "extensions", None)
    return extensions.get(name) if extensions else None


class glTF2ImportMpegExtension:
    """glTF importer user extension, instantiated by the glTF importer for each import."""

    def __init__(self):
        # declaring the extensions allows importing files listing them in extensionsRequired
        self.extensions = [gltf2_io_extensions.Extension(name=n, extension={}, required=True) for n in MPEG_EXTENSIONS]
        self.anchored_nodes = []  # (node index, gltf node)
        self.audio_nodes = []  # (node index, gltf node)

    @property
    def enabled(self):
        return True

    ##############################################################################
    # glTF importer hooks

    def gather_import_texture_after_hook(self, pytexture, node_tree, mh, tex_info, location, label,
                                         color_socket, alpha_socket, is_data, gltf):
        if not self.enabled:
            return
        ext = _ext(pytexture, MPEG_TEXTURE_VIDEO)
        if ext is None:
            return
        tex_node = _find_image_texture_node(node_tree, location, label)
        if tex_node is None:
            gltf.log.warning(f"{MPEG_TEXTURE_VIDEO}: image texture node not found in material '{mh.mat.name}'")
            return
        filepath = self._media_filepath_from_accessor(gltf, ext.get("accessor"))
        if filepath is None:
            return
        image = bpy.data.images.load(filepath, check_existing=True)
        image.source = 'MOVIE'
        tex_node.image = image
        tex_node.image_user.frame_duration = image.frame_duration
        tex_node.image_user.use_auto_refresh = True
        tex_node.image_user.use_cyclic = True

    def gather_import_node_after_hook(self, vnode, gltf_node, blender_object, gltf):
        if not self.enabled or gltf_node is None:
            return
        node_idx = gltf.data.nodes.index(gltf_node)
        if _ext(gltf_node, MPEG_ANCHOR) is not None:
            self.anchored_nodes.append(node_idx)
        if _ext(gltf_node, MPEG_AUDIO_SPATIAL) is not None:
            self.audio_nodes.append(node_idx)

    def gather_import_scene_after_nodes_hook(self, gltf_scene, blender_scene, gltf):
        if not self.enabled:
            return
        # audio first: speakers replace the empties the core importer created for audio nodes
        for node_idx in self.audio_nodes:
            self._import_audio_source(gltf, node_idx, blender_scene)
        self._import_markers(gltf)
        for node_idx in self.anchored_nodes:
            self._import_anchor(gltf, node_idx)

    ##############################################################################
    # MPEG_media

    def _media_filepath_from_accessor(self, gltf, accessor_idx):
        """accessor -> bufferView -> buffer (MPEG_buffer_circular) -> MPEG_media -> media file path"""
        data = gltf.data
        try:
            accessor = data.accessors[accessor_idx]
            buffer = data.buffers[data.buffer_views[accessor.buffer_view].buffer]
            media_idx = _ext(buffer, MPEG_BUFFER_CIRCULAR)["media"]
            media = data.extensions[MPEG_MEDIA]["media"][media_idx]
        except (TypeError, KeyError, IndexError):
            gltf.log.warning(f"{MPEG_MEDIA}: no media found for timed accessor {accessor_idx}")
            return None
        for alternative in media.get("alternatives", []):
            uri = alternative.get("uri")
            if not uri or "://" in uri:
                continue
            filepath = os.path.join(os.path.dirname(gltf.filename), unquote(uri))
            if os.path.isfile(filepath):
                return os.path.normpath(filepath)
            gltf.log.warning(f"{MPEG_MEDIA}: media file not found: {filepath}")
        return None

    ##############################################################################
    # MPEG_audio_spatial

    def _import_audio_source(self, gltf, node_idx, blender_scene):
        gltf_node = gltf.data.nodes[node_idx]
        vnode = gltf.vnodes[node_idx]
        sources = _ext(gltf_node, MPEG_AUDIO_SPATIAL).get("sources") or []
        if len(sources) == 0:
            return
        if len(sources) > 1:
            gltf.log.warning(f"{MPEG_AUDIO_SPATIAL}: node {node_idx} has {len(sources)} audio sources, only the first one is imported")
        src = sources[0]

        obj = vnode.blender_object
        speaker = bpy.data.speakers.new(obj.name)
        accessors = src.get("accessors") or []
        filepath = self._media_filepath_from_accessor(gltf, accessors[0]) if accessors else None
        if filepath is not None:
            speaker.sound = bpy.data.sounds.load(filepath, check_existing=True)
        params = src.get("attenuationParameters") or []
        if len(params) > 0:
            speaker.distance_max = params[0]
        if len(params) > 1:
            speaker.attenuation = params[1]
        if "referenceDistance" in src:
            speaker.distance_reference = src["referenceDistance"]

        distance_model = AUDIO_DISTANCE_MODELS.get(src.get("attenuation"))
        if distance_model is not None:
            blender_scene.audio_distance_model = distance_model

        if obj.type == 'EMPTY':
            vnode.blender_object = _replace_object_data(obj, speaker)
        else:
            # eg. a mesh node with an audio source, keep it and attach a speaker
            child = bpy.data.objects.new(speaker.name, speaker)
            for collection in obj.users_collection:
                collection.objects.link(child)
            child.parent = obj

    ##############################################################################
    # MPEG_anchor

    def _import_markers(self, gltf):
        for trackable in _root_list(gltf, MPEG_ANCHOR, "trackables"):
            if TRACKABLE_TYPES.get(trackable.get("type")) != 'TRACKABLE_MARKER_2D':
                continue
            obj = _node_object(gltf, trackable.get("markerNode"))
            if obj is None:
                gltf.log.warning(f"{MPEG_ANCHOR}: marker node {trackable.get('markerNode')} not found")
                continue
            obj.xr_marker.enabled = True
            obj.xr_marker.type = XRMarkerType.MARKER_2D
            obj.xr_marker.name = obj.name

    def _import_anchor(self, gltf, node_idx):
        obj = gltf.vnodes[node_idx].blender_object
        try:
            anchor = _root_list(gltf, MPEG_ANCHOR, "anchors")[_ext(gltf.data.nodes[node_idx], MPEG_ANCHOR)["anchor"]]
            trackable = _root_list(gltf, MPEG_ANCHOR, "trackables")[anchor["trackable"]]
            trackable_type = TRACKABLE_TYPES[trackable["type"]]
        except (TypeError, KeyError, IndexError):
            gltf.log.warning(f"{MPEG_ANCHOR}: invalid anchor on node {node_idx}")
            return

        xr_anchor = obj.xr_anchor
        xr_anchor.enabled = True
        xr_anchor.trackable_type = trackable_type
        if trackable_type == 'TRACKABLE_CONTROLLER':
            xr_anchor.trackable_controller = trackable.get("path", "")
        elif trackable_type == 'TRACKABLE_PLANE':
            xr_anchor.trackable_plane = PLANE_CONSTRAINTS.get(trackable.get("geometricConstraint"), 'HORIZONTAL_PLANE')
        elif trackable_type == 'TRACKABLE_MARKER_2D':
            marker = _node_object(gltf, trackable.get("markerNode"))
            if marker is not None and marker.xr_marker.enabled:
                xr_anchor.trackable_marker_node_name = marker.xr_marker.name
        elif trackable_type == 'TRACKABLE_MARKER_GEO':
            coords = trackable.get("coordinates") or []
            xr_anchor.trackable_marker_geo = (list(coords) + [0.0, 0.0, 0.0])[:3]
        elif trackable_type == 'TRACKABLE_APPLICATION':
            xr_anchor.trackable_id = str(trackable.get("id", ""))

        xr_anchor.requiresAnchoring = bool(anchor.get("requiresAnchoring", False))
        if "minimumRequiredSpace" in anchor:
            xr_anchor.minimumRequiredSpace = (list(anchor["minimumRequiredSpace"]) + [0.0, 0.0, 0.0])[:3]
        xr_anchor.aligned = ALIGNMENTS.get(anchor.get("aligned"), 'NOT_USED')


##############################################################################
# helpers

def _root_list(gltf, extension_name, key):
    root = (gltf.data.extensions or {}).get(extension_name) or {}
    return root.get(key) or []


def _node_object(gltf, node_idx):
    if not isinstance(node_idx, int) or node_idx not in gltf.vnodes:
        return None
    return gltf.vnodes[node_idx].blender_object


def _find_image_texture_node(node_tree, location, label):
    # the glTF importer places the image texture node 240px left of the texture location
    x, y = location
    for node in node_tree.nodes:
        if node.bl_idname == 'ShaderNodeTexImage' and node.label == label \
                and abs(node.location.x - (x - 240)) < 1e-3 and abs(node.location.y - y) < 1e-3:
            return node
    return None


def _replace_object_data(obj, data):
    """Objects can't change type: create a new object with the same name, hierarchy and transform."""
    name = obj.name
    new_obj = bpy.data.objects.new(name + ".tmp", data)
    for collection in obj.users_collection:
        collection.objects.link(new_obj)
    new_obj.parent = obj.parent
    new_obj.parent_type = obj.parent_type
    new_obj.parent_bone = obj.parent_bone
    new_obj.matrix_parent_inverse = obj.matrix_parent_inverse.copy()
    new_obj.rotation_mode = obj.rotation_mode
    new_obj.matrix_basis = obj.matrix_basis.copy()
    for key in obj.keys():
        new_obj[key] = obj[key]
    for child in obj.children:
        child.parent = new_obj
    bpy.data.objects.remove(obj)
    new_obj.name = name
    return new_obj
