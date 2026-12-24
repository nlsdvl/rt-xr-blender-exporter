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
MPEG_anchor values, see ISO/IEC 23090-14.
Maps the add-on's Blender enum identifiers to the integer values written in glTF, and back.
"""

MPEG_ANCHOR = "MPEG_anchor"

TRACKABLE_TYPE_IDS = {
    'TRACKABLE_FLOOR': 0,
    'TRACKABLE_VIEWER': 1,
    'TRACKABLE_CONTROLLER': 2,
    'TRACKABLE_PLANE': 3,
    'TRACKABLE_MARKER_2D': 4,
    'TRACKABLE_MARKER_3D': 5,
    'TRACKABLE_MARKER_GEO': 6,
    'TRACKABLE_APPLICATION': 7,
}

PLANE_CONSTRAINT_IDS = {
    'HORIZONTAL_PLANE': 0,
    'VERTICAL_PLANE': 1,
}

# 'NOT_USED' is expressed by omitting the property
ALIGNMENT_IDS = {
    'ALIGNED_NOTSCALED': 1,
    'ALIGNED_SCALED': 2,
}


def reverse(ids):
    return {v: k for k, v in ids.items()}
