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
Story data stored in the .blend file.

A cue is a strip of the video sequencer: its start and length set when, and how long, the cue applies.
A movie strip can show its video on a material (a 360 video: the material of an inward-facing sphere).
Rules are user-driven and have no place on a timeline: they are a list on the scene.
Objects are referenced by pointer, so renaming an object keeps its cues and rules.
"""

import bpy

CUE_ACTIONS = [
    ("NONE", "None", "Not a cue: the strip is ignored by the story export"),
    ("show", "Show", "The target is visible while the strip lasts, and hidden otherwise"),
    ("hide", "Hide", "The target is hidden while the strip lasts, and visible otherwise"),
    ("viewport", "Viewport", "The target camera is the recommended viewport"),
    ("emit", "Emit", "A named event, at the start of the strip, for interactivity rules"),
]

RULE_TRIGGERS = [
    ("tap", "Tap", "The user taps the trigger object"),
    ("event", "Event", "A cue emits the event"),
]

RULE_ACTIONS = [
    ("NONE", "None", "Only sets the state"),
    ("play", "Play", "Play the object's media or animation"),
    ("show", "Show", "Show the object"),
    ("hide", "Hide", "Hide the object"),
]


def _is_root(self, obj):
    # only root nodes can be shown or hidden by scene updates
    return obj.parent is None


def _is_root_camera(self, obj):
    return obj.type == "CAMERA" and obj.parent is None


class MPEG_StoryCue(bpy.types.PropertyGroup):
    do: bpy.props.EnumProperty(name="Action", items=CUE_ACTIONS, default="NONE")
    target: bpy.props.PointerProperty(
        name="Target", type=bpy.types.Object, poll=_is_root,
        description="Object shown or hidden. Only objects without a parent can be shown or hidden")
    camera: bpy.props.PointerProperty(
        name="Camera", type=bpy.types.Object, poll=_is_root_camera,
        description="Animated camera, without a parent: its pose is the recommended viewport")
    event: bpy.props.StringProperty(name="Event", description="Name of the event emitted at the start of the strip")
    material: bpy.props.PointerProperty(
        name="Video on", type=bpy.types.Material,
        description="Material that shows the movie, as a video texture in its base color. For a 360 video: the "
                    "material of an inward-facing sphere around the viewer")

    def target_object(self):
        return self.camera if self.do == "viewport" else self.target


class MPEG_StoryRule(bpy.types.PropertyGroup):
    when: bpy.props.EnumProperty(name="When", items=RULE_TRIGGERS, default="tap")
    trigger: bpy.props.PointerProperty(name="Trigger", type=bpy.types.Object, description="Object the user taps")
    event: bpy.props.StringProperty(name="Event", description="Event emitted by a cue")
    condition: bpy.props.StringProperty(name="If", description="Only when this state is set (empty: always)")
    set_state: bpy.props.StringProperty(name="Set", description="State set when the rule applies (empty: none)")
    do: bpy.props.EnumProperty(name="Do", items=RULE_ACTIONS, default="NONE")
    object: bpy.props.PointerProperty(name="Object", type=bpy.types.Object, description="Object the action applies to")


class MPEG_StoryProperties(bpy.types.PropertyGroup):
    rules: bpy.props.CollectionProperty(type=MPEG_StoryRule)
    active_rule: bpy.props.IntProperty(default=0)


CLASSES = (MPEG_StoryCue, MPEG_StoryRule, MPEG_StoryProperties)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Strip.mpeg_story = bpy.props.PointerProperty(type=MPEG_StoryCue)
    bpy.types.Scene.mpeg_story = bpy.props.PointerProperty(type=MPEG_StoryProperties)


def unregister():
    del bpy.types.Scene.mpeg_story
    del bpy.types.Strip.mpeg_story
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
