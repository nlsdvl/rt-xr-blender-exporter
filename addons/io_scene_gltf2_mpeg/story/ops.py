# Copyright (c) 2026 Nils Duval - MotionSpell
# Licensed under the License terms and conditions for use, reproduction,
# and distribution of 5GMAG software (the “License”).
# You may not use this file except in compliance with the License.
# You may obtain a copy of the License at https://www.5g-mag.com/license .
# Unless required by applicable law or agreed to in writing, software distributed under the License is
# distributed on an “AS IS” BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and limitations under the License.

import os

import bpy
from bpy_extras.io_utils import ExportHelper

from . import build, otio_export
from .props import CUE_ACTIONS


class EXPORT_SCENE_OT_mpeg_story(bpy.types.Operator, ExportHelper):
    """Export the scene as glTF with its story: <name>.gltf, <name>.otio, and the story to package,
<name>.story.gltf and <name>.timeline.json"""
    bl_idname = "export_scene.mpeg_story"
    bl_label = "Export MPEG Story"
    bl_options = {"PRESET"}

    filename_ext = ".gltf"
    filter_glob: bpy.props.StringProperty(default="*.gltf", options={"HIDDEN"})
    rate: bpy.props.FloatProperty(name="Viewport rate", description="Viewport samples per second",
                                  default=30, min=1, max=240)
    rules: bpy.props.EnumProperty(
        name="Rules", default="NONE",
        items=[("NONE", "Not converted", "The rules are only in the .otio"),
               ("mpeg", "MPEG", "MPEG_scene_interactivity: no state, no custom events"),
               ("khr", "KHR", "KHR_interactivity: events timed from the graph start, no media control"),
               ("hybrid", "Hybrid", "KHR_interactivity linked to the MPEG media by custom events")],
        description="Interactivity version of the rules in <name>.story.gltf")
    build_story: bpy.props.BoolProperty(
        name="Build story", default=True,
        description="Also write <name>.story.gltf (the scene to play) and <name>.timeline.json (for "
                    "gltf-mpeg-media package). Bind the media in a separate step if this is unchecked")

    def execute(self, context):
        gltf = bpy.path.ensure_ext(self.filepath, ".gltf")
        base = os.path.splitext(gltf)[0]
        try:
            tl, notes = otio_export.story_timeline(context.scene)
        except otio_export.StoryExportError as e:
            self.report({"ERROR"}, f"Story: {e}")
            return {"CANCELLED"}
        # separate files: the build reads .gltf, and the story glTF shares the .bin with it
        result = bpy.ops.export_scene.gltf(filepath=gltf, export_format="GLTF_SEPARATE", use_active_scene=True,
                                           export_cameras=True, export_animations=True,
                                           export_force_sampling=True, export_animation_mode="ACTIONS")
        if "FINISHED" not in result:
            self.report({"ERROR"}, "Story: the glTF export failed")
            return {"CANCELLED"}
        otio_export.otio.adapters.write_to_file(tl, base + ".otio")
        written = [gltf, base + ".otio"]
        if self.build_story:
            try:
                timeline, more = build.build_files(base + ".otio", gltf, base + ".story.gltf",
                                                   base + ".timeline.json", self.rate,
                                                   None if self.rules == "NONE" else self.rules)
            except build.StoryError as e:
                self.report({"ERROR"}, f"Story: {e}")
                return {"CANCELLED"}
            notes += more
            written += [base + ".story.gltf", base + ".timeline.json"]
        for n in notes:
            self.report({"WARNING"}, f"Story: {n}")
        self.report({"INFO"}, "Story: written " + ", ".join(os.path.basename(p) for p in written))
        return {"FINISHED"}


def _free_channel(ed, start, end):
    """The lowest channel with no strip between start and end."""
    for channel in range(1, 129):
        if not any(s.channel == channel and s.left_handle < end and start < s.right_handle for s in ed.strips):
            return channel
    return None


class SEQUENCER_OT_mpeg_story_add_cue(bpy.types.Operator):
    """Add a story cue at the current frame, for the active object"""
    bl_idname = "sequencer.mpeg_story_add_cue"
    bl_label = "Add Story Cue"
    bl_options = {"REGISTER", "UNDO"}

    do: bpy.props.EnumProperty(name="Action", items=[i for i in CUE_ACTIONS if i[0] != "NONE"], default="show")
    seconds: bpy.props.FloatProperty(name="Length (s)", default=2, min=0.05)

    def execute(self, context):
        scene = context.scene
        ed = scene.sequence_editor_create()
        start = scene.frame_current
        length = max(1, round(self.seconds * otio_export.fps(scene)))
        channel = _free_channel(ed, start, start + length)
        if channel is None:
            self.report({"ERROR"}, "no free channel")
            return {"CANCELLED"}
        obj = context.active_object
        name = self.do if obj is None or self.do == "emit" else f"{self.do} {obj.name}"
        strip = ed.strips.new_effect(name=name, type="COLOR", channel=channel, frame_start=start, length=length)
        cue = strip.mpeg_story
        cue.do = self.do
        if obj is not None and obj.parent is None:
            if self.do == "viewport" and obj.type == "CAMERA":
                cue.camera = obj
            elif self.do in ("show", "hide"):
                cue.target = obj
        strip.color = {"show": (0.2, 0.6, 0.3), "hide": (0.6, 0.25, 0.2), "viewport": (0.2, 0.4, 0.7),
                       "emit": (0.7, 0.6, 0.1)}[self.do]
        ed.active_strip = strip
        return {"FINISHED"}


class SCENE_OT_mpeg_story_rule_add(bpy.types.Operator):
    """Add an interactivity rule"""
    bl_idname = "scene.mpeg_story_rule_add"
    bl_label = "Add Rule"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        story = context.scene.mpeg_story
        story.rules.add()
        story.active_rule = len(story.rules) - 1
        return {"FINISHED"}


class SCENE_OT_mpeg_story_rule_remove(bpy.types.Operator):
    """Remove the selected rule"""
    bl_idname = "scene.mpeg_story_rule_remove"
    bl_label = "Remove Rule"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        story = context.scene.mpeg_story
        return 0 <= story.active_rule < len(story.rules)

    def execute(self, context):
        story = context.scene.mpeg_story
        story.rules.remove(story.active_rule)
        story.active_rule = min(story.active_rule, len(story.rules) - 1)
        return {"FINISHED"}


CLASSES = (EXPORT_SCENE_OT_mpeg_story, SEQUENCER_OT_mpeg_story_add_cue, SCENE_OT_mpeg_story_rule_add,
           SCENE_OT_mpeg_story_rule_remove)
