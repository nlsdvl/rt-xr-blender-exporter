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

from .blender.ui.anchoring import register_xr_anchors, unregister_xr_anchors
from . import story

bl_info = {
    "name": "rt-xr-blender-exporter",
    "author": "Nils Duval",
    "description": "Import and export MPEG_* glTF extensions in Blender",
    "blender": (4, 5, 0),
    "version": (2, 0, 0),
    "location": "File > Import-Export",
    "category": "Import-Export",
    "tracker_url": "https://github.com/5G-MAG/rt-xr-blender-exporter/issues"
}

PANEL_NAME = "MPEG Extensions"


def get_version_string():
    return '.'.join(str(v) for v in bl_info['version'])


class MPEG_ExporterProperties(bpy.types.PropertyGroup):

    enabled: bpy.props.BoolProperty(
        name='MPEG glTF extensions',
        description='Enable MPEG glTF export extensions',
        default=True,
    )

    enable_video_textures: bpy.props.BoolProperty(
        name='MPEG_texture_video',
        description='Enable MPEG_texture_video export',
        default=True,
    )

    enable_spatial_audio: bpy.props.BoolProperty(
        name='MPEG_audio_spatial',
        description='Enable MPEG_audio_spatial export',
        default=True,
    )

    media_export: bpy.props.BoolProperty(
        name='media export',
        description='Copy medias to export dir',
        default=True,
    )

    # TODO: autodetect & use manual config to force re-encoding
    audio_object_codec: bpy.props.EnumProperty(
        items= [
            ('MP3', "mp3", ""),
            ('AAC', "aac", "")
        ],
        name='audio object codec',
        description='audio codec used for audio sources of type "Object"',
    )


class MPEG_ImporterProperties(bpy.types.PropertyGroup):

    enabled: bpy.props.BoolProperty(
        name='MPEG glTF extensions',
        description='Import MPEG_* glTF extensions (video textures, spatial audio, XR anchoring)',
        default=True,
    )


def draw_export(context, layout):
    props = context.scene.MPEG_ExporterProperties
    header, body = layout.panel("GLTF_addon_mpeg_exporter", default_closed=False)
    header.use_property_split = False
    header.prop(props, 'enabled', text="")
    header.label(text=PANEL_NAME)
    if body is not None:
        body.active = props.enabled
        body.prop(props, 'enable_video_textures', text="MPEG_texture_video")
        body.prop(props, 'enable_spatial_audio', text="MPEG_audio_spatial")
        body.prop(props, 'media_export', text="Copy media files to output dir")
        body.prop(props, 'audio_object_codec', text="Codec for Object audio sources")


def draw_import(context, layout):
    props = context.scene.MPEG_ImporterProperties
    header, _ = layout.panel("GLTF_addon_mpeg_importer", default_closed=False)
    header.use_property_split = False
    header.prop(props, 'enabled', text="")
    header.label(text=PANEL_NAME)


def register():
    register_xr_anchors()
    bpy.utils.register_class(MPEG_ExporterProperties)
    bpy.utils.register_class(MPEG_ImporterProperties)
    bpy.types.Scene.MPEG_ExporterProperties = bpy.props.PointerProperty(type=MPEG_ExporterProperties)
    bpy.types.Scene.MPEG_ImporterProperties = bpy.props.PointerProperty(type=MPEG_ImporterProperties)
    from io_scene_gltf2 import exporter_extension_layout_draw
    exporter_extension_layout_draw[PANEL_NAME] = draw_export
    story.register()


def unregister():
    story.unregister()
    from io_scene_gltf2 import exporter_extension_layout_draw
    exporter_extension_layout_draw.pop(PANEL_NAME, None)
    del bpy.types.Scene.MPEG_ImporterProperties
    del bpy.types.Scene.MPEG_ExporterProperties
    bpy.utils.unregister_class(MPEG_ImporterProperties)
    bpy.utils.unregister_class(MPEG_ExporterProperties)
    unregister_xr_anchors()


##################################################################################
# glTF exporter / importer user extensions, looked up by name by the glTF add-on

from .exp.mpeg_export import glTF2ExportMpegExtension
from .imp.mpeg_import import glTF2ImportMpegExtension


def glTF2_pre_export_callback(export_settings):
    props = bpy.context.scene.MPEG_ExporterProperties
    export_settings["mpeg_media_exports"] = props.media_export
    export_settings["mpeg_enable_video_textures"] = props.enable_video_textures
    export_settings["mpeg_enable_spatial_audio"] = props.enable_spatial_audio
    export_settings["mpeg_audio_object_codec"] = props.audio_object_codec


class glTF2ExportUserExtension(glTF2ExportMpegExtension):

    @property
    def enabled(self):
        return bpy.context.scene.MPEG_ExporterProperties.enabled


class glTF2ImportUserExtension(glTF2ImportMpegExtension):

    @property
    def enabled(self):
        return bpy.context.scene.MPEG_ImporterProperties.enabled
