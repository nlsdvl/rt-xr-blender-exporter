"""
Export / import round-trip test of the MPEG_* glTF extensions.

Runs inside Blender, see tests/run_tests.sh:
    blender -b --factory-startup --python-exit-code 1 --python tests/test_roundtrip.py -- <work dir>

Requires ffmpeg to generate the test media.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

import importlib

import addon_utils
import bpy

# module name of the add-on: "bl_ext.<repository>.io_scene_gltf2_mpeg" when installed as an extension
ADDON = os.environ.get("MPEG_ADDON_MODULE", "io_scene_gltf2_mpeg")

failures = []


def check(cond, msg):
    if cond:
        print(f"  ok    {msg}")
    else:
        print(f"  FAIL  {msg}")
        failures.append(msg)


def make_media(work_dir: Path):
    media = work_dir / "media"
    media.mkdir(parents=True, exist_ok=True)
    ff = ["ffmpeg", "-y", "-loglevel", "error"]
    subprocess.run(ff + ["-f", "lavfi", "-i", "testsrc=size=64x32:rate=25:duration=1",
                         "-pix_fmt", "yuv420p", "-c:v", "libx264", str(media / "video.mp4")], check=True)
    subprocess.run(ff + ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1",
                         "-ac", "1", str(media / "audio.mp3")], check=True)
    subprocess.run(ff + ["-f", "lavfi", "-i", "testsrc=size=32x32:rate=1:duration=1",
                         "-frames:v", "1", str(media / "marker.png")], check=True)
    return media


def reset_scene():
    bpy.ops.wm.read_homefile(use_empty=True)
    bpy.context.scene.MPEG_ExporterProperties.enabled = True
    bpy.context.scene.MPEG_ImporterProperties.enabled = True


def build_scene(media: Path):
    XRMarkerFactory = importlib.import_module(ADDON + ".blender.ui.markers").XRMarkerFactory

    scene = bpy.context.scene
    scene.audio_distance_model = 'LINEAR_CLAMPED'

    # mesh with a video texture
    bpy.ops.mesh.primitive_plane_add(size=2)
    screen = bpy.context.active_object
    screen.name = "Screen"
    mat = bpy.data.materials.new("VideoMaterial")
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True  # always true, and deprecated, since Blender 5.0
    bsdf = next(n for n in mat.node_tree.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled')
    tex = mat.node_tree.nodes.new('ShaderNodeTexImage')
    tex.image = bpy.data.images.load(str(media / "video.mp4"))
    tex.image.source = 'MOVIE'
    mat.node_tree.links.new(bsdf.inputs['Base Color'], tex.outputs['Color'])
    screen.data.materials.append(mat)
    screen.xr_anchor.enabled = True
    screen.xr_anchor.trackable_type = 'TRACKABLE_FLOOR'
    screen.xr_anchor.requiresAnchoring = True
    screen.xr_anchor.minimumRequiredSpace = (1.0, 2.0, 3.0)
    screen.xr_anchor.aligned = 'ALIGNED_SCALED'

    # speaker, child of the screen
    speaker_data = bpy.data.speakers.new("Speaker")
    speaker_data.sound = bpy.data.sounds.load(str(media / "audio.mp3"))
    speaker_data.distance_max = 42.0
    speaker_data.attenuation = 0.5
    speaker_data.distance_reference = 2.0
    speaker = bpy.data.objects.new("Speaker", speaker_data)
    scene.collection.objects.link(speaker)
    speaker.parent = screen
    speaker.location = (0.0, 1.0, 0.5)
    speaker.xr_anchor.enabled = True
    speaker.xr_anchor.trackable_type = 'TRACKABLE_CONTROLLER'
    speaker.xr_anchor.trackable_controller = "/user/hand/left"

    # 2D marker + node anchored to it
    marker_img = bpy.data.images.load(str(media / "marker.png"))
    marker = XRMarkerFactory.create_xr_marker_2d(marker_img)
    marker.location = (3.0, 0.0, 0.0)
    bpy.ops.mesh.primitive_cube_add(size=0.5, location=(3.0, 0.0, 0.5))
    cube = bpy.context.active_object
    cube.name = "OnMarker"
    cube.xr_anchor.enabled = True
    cube.xr_anchor.trackable_type = 'TRACKABLE_MARKER_2D'
    cube.xr_anchor.trackable_marker_node_name = marker.xr_marker.name

    # plane + geo anchors
    empty = bpy.data.objects.new("OnPlane", None)
    scene.collection.objects.link(empty)
    empty.xr_anchor.enabled = True
    empty.xr_anchor.trackable_type = 'TRACKABLE_PLANE'
    empty.xr_anchor.trackable_plane = 'VERTICAL_PLANE'

    geo = bpy.data.objects.new("OnGeo", None)
    scene.collection.objects.link(geo)
    geo.xr_anchor.enabled = True
    geo.xr_anchor.trackable_type = 'TRACKABLE_MARKER_GEO'
    geo.xr_anchor.trackable_marker_geo = (48.85, 2.35, 35.0)

    return marker.name


def export(filepath: Path):
    bpy.ops.export_scene.gltf(filepath=str(filepath), export_format='GLTF_SEPARATE', export_extras=True)


def load_gltf(filepath: Path):
    with open(filepath) as f:
        return json.load(f)


def node_by_name(gltf, name):
    for i, n in enumerate(gltf["nodes"]):
        if n.get("name") == name:
            return i, n
    return None, None


def media_uri_from_accessor(gltf, accessor_idx):
    accessor = gltf["accessors"][accessor_idx]
    buffer = gltf["buffers"][gltf["bufferViews"][accessor["bufferView"]]["buffer"]]
    media_idx = buffer["extensions"]["MPEG_buffer_circular"]["media"]
    return gltf["extensions"]["MPEG_media"]["media"][media_idx]["alternatives"][0]["uri"]


def check_exported(gltf_path: Path, marker_name):
    print(f"checking export: {gltf_path}")
    gltf = load_gltf(gltf_path)
    out_dir = gltf_path.parent
    for ext in ("MPEG_media", "MPEG_buffer_circular", "MPEG_accessor_timed",
                "MPEG_texture_video", "MPEG_audio_spatial", "MPEG_anchor"):
        check(ext in gltf.get("extensionsUsed", []), f"{ext} in extensionsUsed")

    # video texture
    video_textures = [t for t in gltf.get("textures", []) if "MPEG_texture_video" in t.get("extensions", {})]
    check(len(video_textures) == 1, "one MPEG_texture_video texture")
    if video_textures:
        ext = video_textures[0]["extensions"]["MPEG_texture_video"]
        check((ext["width"], ext["height"]) == (64, 32), "video texture size")
        uri = media_uri_from_accessor(gltf, ext["accessor"])
        check(uri == "video.mp4", f"video media uri ({uri})")
        check((out_dir / uri).is_file(), "video media copied")

    # audio source
    _, spk = node_by_name(gltf, "Speaker")
    check(spk is not None and "MPEG_audio_spatial" in spk.get("extensions", {}), "speaker node has MPEG_audio_spatial")
    if spk is not None and "MPEG_audio_spatial" in spk.get("extensions", {}):
        src = spk["extensions"]["MPEG_audio_spatial"]["sources"][0]
        check(src["attenuation"] == "linearDistance", "audio attenuation model")
        check(src["attenuationParameters"] == [42.0, 0.5], "audio attenuation parameters")
        check(src["referenceDistance"] == 2.0, "audio reference distance")
        uri = media_uri_from_accessor(gltf, src["accessors"][0])
        check(uri == "audio.mp3", f"audio media uri ({uri})")
        check((out_dir / uri).is_file(), "audio media copied")
        check(len(gltf["extensions"]["MPEG_media"]["media"]) == 2, "two media")

    # anchors
    anchor_ext = gltf.get("extensions", {}).get("MPEG_anchor", {})
    trackables = anchor_ext.get("trackables", [])
    anchors = anchor_ext.get("anchors", [])
    check(len(anchors) == 5, f"5 anchors ({len(anchors)})")

    def trackable_of(name):
        _, n = node_by_name(gltf, name)
        a = anchors[n["extensions"]["MPEG_anchor"]["anchor"]]
        return a, trackables[a["trackable"]]

    a, t = trackable_of("Screen")
    check(t == {"type": 0}, "floor trackable")
    check(a["requiresAnchoring"] is True and a["minimumRequiredSpace"] == [1.0, 2.0, 3.0] and a["aligned"] == 2,
          "anchor properties")
    a, t = trackable_of("Speaker")
    check(t == {"type": 2, "path": "/user/hand/left"}, "controller trackable")
    a, t = trackable_of("OnPlane")
    check(t == {"type": 3, "geometricConstraint": 1}, "plane trackable")
    a, t = trackable_of("OnGeo")
    check(t["type"] == 6 and [round(c, 2) for c in t["coordinates"]] == [48.85, 2.35, 35.0], "geo trackable")
    a, t = trackable_of("OnMarker")
    marker_idx, _ = node_by_name(gltf, marker_name)
    check(t == {"type": 4, "markerNode": marker_idx}, "marker trackable references marker node")
    in_scene = set(gltf["scenes"][0]["nodes"])
    for n in gltf["nodes"]:
        in_scene.update(n.get("children", []))
    check(marker_idx not in in_scene, "marker node is not instantiated in the scene")
    return gltf


def import_gltf(filepath: Path):
    bpy.ops.import_scene.gltf(filepath=str(filepath))


def check_imported(marker_name):
    print("checking import")
    objs = bpy.data.objects

    # video texture
    movie_nodes = [n for m in bpy.data.materials if m.node_tree for n in m.node_tree.nodes
                   if n.bl_idname == 'ShaderNodeTexImage' and n.image and n.image.source == 'MOVIE']
    check(len(movie_nodes) == 1, "material with a movie image texture")
    if movie_nodes:
        check(Path(bpy.path.abspath(movie_nodes[0].image.filepath)).name == "video.mp4", "movie image file")

    # speaker
    spk = objs.get("Speaker")
    check(spk is not None and spk.type == 'SPEAKER', "speaker object")
    if spk is not None and spk.type == 'SPEAKER':
        check(spk.data.sound is not None and Path(spk.data.sound.filepath).name == "audio.mp3", "speaker sound")
        check(abs(spk.data.distance_max - 42.0) < 1e-6, "speaker distance_max")
        check(abs(spk.data.attenuation - 0.5) < 1e-6, "speaker attenuation")
        check(abs(spk.data.distance_reference - 2.0) < 1e-6, "speaker distance_reference")
        check(spk.parent is not None and spk.parent.name == "Screen", "speaker parent")
        check((spk.matrix_world.translation - objs["Screen"].matrix_world @ __import__("mathutils").Vector((0, 1, 0.5))).length < 1e-4,
              "speaker transform")
        check(spk.xr_anchor.enabled and spk.xr_anchor.trackable_type == 'TRACKABLE_CONTROLLER'
              and spk.xr_anchor.trackable_controller == "/user/hand/left", "speaker anchor")
    check(bpy.context.scene.audio_distance_model == 'LINEAR_CLAMPED', "scene audio distance model")

    # anchors
    screen = objs.get("Screen")
    check(screen is not None and screen.xr_anchor.enabled and screen.xr_anchor.trackable_type == 'TRACKABLE_FLOOR',
          "floor anchor")
    if screen is not None:
        check(screen.xr_anchor.requiresAnchoring and tuple(screen.xr_anchor.minimumRequiredSpace) == (1.0, 2.0, 3.0)
              and screen.xr_anchor.aligned == 'ALIGNED_SCALED', "anchor properties")
    on_plane = objs.get("OnPlane")
    check(on_plane is not None and on_plane.xr_anchor.trackable_type == 'TRACKABLE_PLANE'
          and on_plane.xr_anchor.trackable_plane == 'VERTICAL_PLANE', "plane anchor")
    on_geo = objs.get("OnGeo")
    check(on_geo is not None and on_geo.xr_anchor.trackable_type == 'TRACKABLE_MARKER_GEO'
          and [round(c, 2) for c in on_geo.xr_anchor.trackable_marker_geo] == [48.85, 2.35, 35.0], "geo anchor")
    marker = objs.get(marker_name)
    check(marker is not None and marker.xr_marker.enabled and marker.xr_marker.name == marker_name, "marker object")
    on_marker = objs.get("OnMarker")
    check(on_marker is not None and on_marker.xr_anchor.trackable_type == 'TRACKABLE_MARKER_2D'
          and on_marker.xr_anchor.trackable_marker_node_name == marker_name, "marker anchor")


def comparable_root_extensions(gltf):
    """root extensions, with marker node indices replaced by names, as node order may change"""
    ext = json.loads(json.dumps(gltf["extensions"]))
    for t in ext.get("MPEG_anchor", {}).get("trackables", []):
        if "markerNode" in t:
            t["markerNode"] = gltf["nodes"][t["markerNode"]]["name"]
    return ext


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    work_dir = Path(argv[0]) if argv else Path(tempfile.mkdtemp(prefix="mpeg_gltf_test_"))
    shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True)

    print(f"Blender {bpy.app.version_string}, work dir: {work_dir}")
    if ADDON not in bpy.context.preferences.addons:
        addon_utils.enable(ADDON, default_set=True, handle_error=None)
    check(ADDON in bpy.context.preferences.addons, "add-on enabled")

    media = make_media(work_dir)

    reset_scene()
    marker_name = build_scene(media)
    export(work_dir / "export1" / "scene.gltf")
    gltf1 = check_exported(work_dir / "export1" / "scene.gltf", marker_name)

    # GLB export must work too
    export(work_dir / "export_glb" / "scene.glb")
    check((work_dir / "export_glb" / "video.mp4").is_file(), "glb export copies media")

    reset_scene()
    import_gltf(work_dir / "export1" / "scene.gltf")
    check_imported(marker_name)

    # re-exporting the imported scene produces the same extensions
    export(work_dir / "export2" / "scene.gltf")
    gltf2 = check_exported(work_dir / "export2" / "scene.gltf", marker_name)
    for key in ("extensionsUsed", "extensionsRequired"):
        check(sorted(gltf1.get(key, [])) == sorted(gltf2.get(key, [])), f"round-trip: same {key}")
    check(comparable_root_extensions(gltf1) == comparable_root_extensions(gltf2), "round-trip: same root extensions")
    for gltf in (gltf1, gltf2):
        leaked = [n["name"] for n in gltf["nodes"] if {"xr_anchor", "xr_marker"} & set(n.get("extras", {}))]
        leaked += ["scene"] if "MPEG_ExporterProperties" in gltf["scenes"][0].get("extras", {}) else []
        check(not leaked, f"add-on properties are not exported as extras ({leaked})")

    # disabling the import extension falls back to the core importer behaviour
    reset_scene()
    bpy.context.scene.MPEG_ImporterProperties.enabled = False
    import_gltf(work_dir / "export1" / "scene.gltf")
    check(bpy.data.objects["Speaker"].type == 'EMPTY', "import disabled: speaker node imported as empty")

    print()
    if failures:
        print(f"{len(failures)} FAILED:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)
    print("ALL PASSED")


try:
    main()
except SystemExit:
    raise
except BaseException:
    traceback.print_exc()
    sys.exit(1)
