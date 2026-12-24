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

from ..compat import gltf2_io, gltf2_io_extensions, ComponentType, DataType, get_image_texture_node
from ..exp.mpeg_media import MediaLibrary, MediaFrame

MPEG_TEXTURE_VIDEO = "MPEG_texture_video"


# material input socket -> glTF material texture slot
VIDEO_TEXTURE_SLOTS = (
    (("Base Color",), "base_color_texture"),
    (("Emission Color", "Emission"), "emissive_texture"),
)


class VideoTextures:
    """MPEG_texture_video extensions of the export, keyed by image, so that a video is exported once."""

    extensions = {}

    @classmethod
    def reset(cls):
        cls.extensions = {}

    @classmethod
    def get(cls, image, export_settings):
        if image.name not in cls.extensions:
            ext = _get_video_texture_extension(image, export_settings)
            cls.extensions[image.name] = None if ext is None else gltf2_io_extensions.Extension(
                name=MPEG_TEXTURE_VIDEO,
                extension=ext
            )
        return cls.extensions[image.name]


def get_video_texture_extension(shader_socket, export_settings):
    """MPEG_texture_video extension for a texture gathered by the glTF exporter."""
    if not export_settings["mpeg_enable_video_textures"]:
        return None
    tex = get_image_texture_node(shader_socket, export_settings)
    if tex is None:
        return None
    return VideoTextures.get(tex.shader_node.image, export_settings)


def add_material_video_textures(gltf_material, blender_material, export_settings):
    """
    The glTF exporter fails to encode a fallback image for movie textures and drops them,
    add the textures it dropped, with an MPEG_texture_video extension and no image source.
    """
    if not export_settings["mpeg_enable_video_textures"]:
        return
    if blender_material is None or blender_material.node_tree is None:
        return
    bsdf = next((n for n in blender_material.node_tree.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled'), None)
    if bsdf is None:
        return
    for socket_names, slot in VIDEO_TEXTURE_SLOTS:
        socket = next((bsdf.inputs[n] for n in socket_names if n in bsdf.inputs), None)
        if socket is None:
            continue
        image = _find_linked_movie(socket)
        if image is None:
            continue
        holder = gltf_material if slot == "emissive_texture" else gltf_material.pbr_metallic_roughness
        if holder is None:
            continue
        texture_info = getattr(holder, slot)
        if texture_info is not None:
            # exported by the glTF exporter, extension added by the texture hook
            continue
        ext = VideoTextures.get(image, export_settings)
        if ext is None:
            continue
        texture = gltf2_io.Texture(
            extensions={MPEG_TEXTURE_VIDEO: ext},
            extras=None,
            name=image.name,
            sampler=None,
            source=None
        )
        setattr(holder, slot, gltf2_io.TextureInfo(extensions=None, extras=None, index=texture, tex_coord=None))
        if slot == "emissive_texture" and gltf_material.emissive_factor is None:
            gltf_material.emissive_factor = [1.0, 1.0, 1.0]


def _find_linked_movie(socket):
    """Image of the first image texture node upstream of socket, if it is a movie."""
    visited = set()
    sockets = [socket]
    while sockets:
        s = sockets.pop(0)
        for link in s.links:
            node = link.from_node
            if node.name in visited:
                continue
            visited.add(node.name)
            if node.bl_idname == 'ShaderNodeTexImage':
                if node.image is not None and node.image.source == 'MOVIE':
                    return node.image
                continue
            sockets.extend(i for i in node.inputs if i.is_linked)
    return None


def _get_video_texture_extension(img, export_settings):
    # glTF assumes sRGB images
    # TODO: investigate non RGB data (num channels, yuv ...)
    if img is None:
        return None
    if img.source != 'MOVIE':
        return None
    if img.filepath_from_user() == '':
        return None
    if (img.size[0] == 0) or (img.size[1] == 0):
        print(f'invalid image size: {img}')
        return None
    if img.use_deinterlace:
        return None
    if img.depth != 24:
        return None
    
    return {
        "accessor": _get_video_texture_accessor(img, export_settings),
        "width": img.size[0],
        "height": img.size[1],
        "format": "RGB" 
    }


def _get_video_texture_accessor(image, export_settings) -> gltf2_io.Accessor:
    # several assumptions here:
    # 1. pipeline decodes RGB24 image textures
    # 2. single image texture per buffer, so buffer.byte_length is known

    count = image.size[0] * image.size[1]

    accessor = gltf2_io.Accessor(
        buffer_view=None, 
        byte_offset=0, 
        component_type=ComponentType.UnsignedByte, 
        count=count, 
        extensions=None, 
        extras=None,
        max=None, 
        min=None, 
        name="MPEG_texture_video.accessor", 
        normalized=False,
        sparse=None, 
        type=DataType.Vec3
    )

    media = MediaLibrary.get_video_media(image, export_settings)
    frame = MediaFrame(media)
    frame.add_buffer_view(accessors=[accessor], suggestedUpdateRate=bpy.context.scene.render.fps)
    frame.finalize()
    return accessor
