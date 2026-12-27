# Copyright (c) 2026 Nils Duval - MotionSpell
# Licensed under the License terms and conditions for use, reproduction,
# and distribution of 5GMAG software (the “License”).
# You may not use this file except in compliance with the License.
# You may obtain a copy of the License at https://www.5g-mag.com/license .
# Unless required by applicable law or agreed to in writing, software distributed under the License is
# distributed on an “AS IS” BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and limitations under the License.

import bpy


class SEQUENCER_PT_mpeg_story_cue(bpy.types.Panel):
    """Story cue of the active strip, in the sequencer sidebar"""
    bl_space_type = "SEQUENCE_EDITOR"
    bl_region_type = "UI"
    bl_category = "Story"
    bl_label = "Story Cue"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.operator_menu_enum("sequencer.mpeg_story_add_cue", "do", text="Add Cue", icon="ADD")
        ed = context.scene.sequence_editor
        strip = ed.active_strip if ed else None
        if strip is None:
            layout.label(text="No active strip")
            return
        cue = strip.mpeg_story
        layout.label(text=strip.name, icon="SEQ_STRIP_DUPLICATE")
        if strip.type == "MOVIE":
            layout.prop(cue, "material")
        layout.prop(cue, "do")
        if cue.do in ("show", "hide"):
            layout.prop(cue, "target")
        elif cue.do == "viewport":
            layout.prop(cue, "camera")
        elif cue.do == "emit":
            layout.prop(cue, "event")
        if cue.do != "NONE" and strip.mute:
            layout.label(text="Muted: not exported", icon="INFO")


class SCENE_UL_mpeg_story_rules(bpy.types.UIList):
    def draw_item(self, context, layout, data, rule, icon, active_data, active_propname, index):
        if rule.when == "tap":
            when = f"tap {rule.trigger.name}" if rule.trigger else "tap ?"
        else:
            when = rule.event or "event ?"
        parts = [when]
        if rule.condition:
            parts.append(f"if {rule.condition}")
        if rule.set_state:
            parts.append(f"set {rule.set_state}")
        if rule.do != "NONE":
            parts.append(f"{rule.do} {rule.object.name if rule.object else '?'}")
        layout.label(text=", ".join(parts))


class SCENE_PT_mpeg_story_rules(bpy.types.Panel):
    """Interactivity rules of the story"""
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "scene"
    bl_label = "Story Rules"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        story = context.scene.mpeg_story
        row = layout.row()
        row.template_list("SCENE_UL_mpeg_story_rules", "", story, "rules", story, "active_rule", rows=3)
        col = row.column(align=True)
        col.operator("scene.mpeg_story_rule_add", icon="ADD", text="")
        col.operator("scene.mpeg_story_rule_remove", icon="REMOVE", text="")
        if not 0 <= story.active_rule < len(story.rules):
            return
        rule = story.rules[story.active_rule]
        layout.use_property_split = True
        layout.prop(rule, "when")
        layout.prop(rule, "trigger" if rule.when == "tap" else "event")
        layout.prop(rule, "condition")
        layout.prop(rule, "set_state")
        layout.prop(rule, "do")
        if rule.do != "NONE":
            layout.prop(rule, "object")


def menu_export(self, context):
    self.layout.operator("export_scene.mpeg_story", text="MPEG Story (.gltf + .otio)")


CLASSES = (SEQUENCER_PT_mpeg_story_cue, SCENE_UL_mpeg_story_rules, SCENE_PT_mpeg_story_rules)
