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
Story authoring: cues as sequencer strips, interactivity rules on the scene, and an export that writes the
glTF, the story as OpenTimelineIO (.otio), and the timeline that gltf-mpeg-media packages.

OpenTimelineIO is the copy bundled with Blender. Without it, the module is not registered and the rest of
the add-on works as before.
"""

import bpy

try:
    import opentimelineio  # noqa: F401
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

_registered = False


def register():
    global _registered
    if not AVAILABLE:
        print("rt-xr-blender-exporter: OpenTimelineIO is not available in this Blender, story authoring is disabled")
        return
    from . import ops, props, ui
    props.register()
    for c in ops.CLASSES + ui.CLASSES:
        bpy.utils.register_class(c)
    bpy.types.TOPBAR_MT_file_export.append(ui.menu_export)
    _registered = True


def unregister():
    global _registered
    if not _registered:
        return
    from . import ops, props, ui
    bpy.types.TOPBAR_MT_file_export.remove(ui.menu_export)
    for c in reversed(ops.CLASSES + ui.CLASSES):
        bpy.utils.unregister_class(c)
    props.unregister()
    _registered = False
