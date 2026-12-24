#!/usr/bin/env python3
"""Build the timeline of a story outside Blender: see addons/io_scene_gltf2_mpeg/story/build.py.

    tools/story_build.py story.otio scene.gltf -o scene.story.gltf -t scene.timeline.json

Needs OpenTimelineIO (pip install opentimelineio).
"""
import importlib.util
import os

# loaded by path: importing the add-on package would import bpy
_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir,
                     "addons", "io_scene_gltf2_mpeg", "story", "build.py")
_spec = importlib.util.spec_from_file_location("mpeg_story_build", _PATH)
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

if __name__ == "__main__":
    build.main()
