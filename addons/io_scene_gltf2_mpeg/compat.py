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
Single place importing internals of Blender's bundled glTF add-on (io_scene_gltf2),
whose module layout changes between Blender releases.
"""

from io_scene_gltf2.io.com import gltf2_io, gltf2_io_extensions  # noqa: F401
from io_scene_gltf2.io.com.constants import ComponentType, DataType  # noqa: F401
from io_scene_gltf2.blender.exp.material.search_node_tree import get_texture_node_from_socket


def get_image_texture_node(socket, export_settings):
    """
    Returns the ShaderNodeTexImage wrapper (with a .shader_node attribute) linked to a socket
    as passed to the gather_texture_hook, or None.
    """
    return get_texture_node_from_socket(socket, export_settings)
