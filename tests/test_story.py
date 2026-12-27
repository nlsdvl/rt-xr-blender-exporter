"""
Story authoring test: cues as sequencer strips and rules in Blender, exported to glTF + OpenTimelineIO, built
into the timeline that gltf-mpeg-media packages, and packaged when gltf-mpeg-media is available.

Runs inside Blender, see tests/run_tests.sh:
    blender -b --factory-startup --python-exit-code 1 --python tests/test_story.py -- <work dir>

Packaging is checked when STORY_PACKAGE_PYTHON names a Python with gltf-mpeg-media (rt-xr-content
tools/gltf-mpeg-media, with sceneDynamic and viewportRecommended) and OpenTimelineIO. GPAC_PATH is passed on.

Requires ffmpeg to generate the soundtrack and the 360 video, and MP4Box to package the video.
"""

import json
import math
import re
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import addon_utils
import bmesh
import bpy
import opentimelineio as otio

sys.path.insert(0, str(Path(__file__).resolve().parent / "story"))
from check_interactivity import khr_problems, mpeg_problems  # noqa: E402

ADDON = os.environ.get("MPEG_ADDON_MODULE", "io_scene_gltf2_mpeg")
REPO = Path(__file__).resolve().parent.parent
FPS, SECONDS = 24, 60

failures = []


def check(cond, msg):
    print(f"  {'ok  ' if cond else 'FAIL'}  {msg}")
    if not cond:
        failures.append(msg)


def frame(seconds):
    """Scene frame at story time `seconds`: the story starts at the scene's first frame (1)."""
    return 1 + round(seconds * FPS)


def yaw(degrees):
    """glTF rotation (x, y, z, w) of a camera looking horizontally, turned by `degrees` about the up axis."""
    r = math.radians(degrees) / 2
    return (0.0, math.sin(r), 0.0, math.cos(r))


CUBES = {"Gun_Solid": (0, 3, 1), "Gun_Xray": (0, 3, 1), "Cable_1": (2, 4, 0.1), "Cable_2": (3, 5, 0.1),
         "Cable_3": (4, 6, 0.1), "Message": (3, 5, 0.6), "Cut_Mark": (3, 5, 0.4), "CommandPost": (5, 7, 1)}
GUIDE = [(0, 0), (5, 0), (20, -36), (40, -31), (60, 0)]  # (seconds, yaw)

# (channel name, [(strip name, start s, end s, action, target or event)])
LANES = [
    ("Guide", [("Guided look", 0, 60, "viewport", "GuideCam")]),
    ("Gun", [("Gun solid", 0, 8, "show", "Gun_Solid"), ("Gun transparent", 8, 60, "show", "Gun_Xray")]),
    ("Cable 1", [("Cable 1", 14, 60, "show", "Cable_1")]),
    ("Cable 2", [("Cable 2", 18, 36, "show", "Cable_2")]),
    ("Cable 3", [("Cable 3", 22, 60, "show", "Cable_3")]),
    ("Message", [("Message", 28, 36, "show", "Message")]),
    ("Events", [("Line cut", 36, 36.5, "emit", "line_cut")]),
]

# the expected visible objects after each scene update, from the cues above and the cut mark cue added by the
# operator; Cable_3 is renamed before export; the panorama sphere is always visible
EXPECTED = [
    (0, ["CommandPost", "GuideCam", "Gun_Solid", "Panorama"]),
    (8, ["CommandPost", "GuideCam", "Gun_Xray", "Panorama"]),
    (14, ["Cable_1", "CommandPost", "GuideCam", "Gun_Xray", "Panorama"]),
    (18, ["Cable_1", "Cable_2", "CommandPost", "GuideCam", "Gun_Xray", "Panorama"]),
    (22, ["Cable_1", "Cable_2", "Cable_C", "CommandPost", "GuideCam", "Gun_Xray", "Panorama"]),
    (28, ["Cable_1", "Cable_2", "Cable_C", "CommandPost", "GuideCam", "Gun_Xray", "Message", "Panorama"]),
    (36, ["Cable_1", "Cable_C", "CommandPost", "Cut_Mark", "GuideCam", "Gun_Xray", "Panorama"]),
]

RULES = [
    {"when": "tap", "target": "Cable_1", "set": {"cable1": True}},
    {"when": "tap", "target": "Cable_2", "if": "cable1", "set": {"cable2": True}},
    {"when": "line_cut", "if": "cable2", "do": "play", "object": "Message"},
    # without state: MPEG interactivity can carry these
    {"when": "tap", "target": "CommandPost", "do": "hide", "object": "Cut_Mark"},
    {"when": "tap", "target": "Gun_Xray", "do": "play", "object": "Message"},
]


def cube_mesh(name):
    m = bpy.data.meshes.new(name)
    v = [(x, y, z) for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    m.from_pydata(v, [], f)
    return m


PANORAMA_SECONDS = 62  # longer than the story: cut at its end
PANORAMA_SIZE = (960, 480)


def panorama_sphere():
    """An inward-facing UV sphere around the viewer, unlit: the screen of the 360 video."""
    mesh = bpy.data.meshes.new("Panorama")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=20, calc_uvs=True)
    # mirrored, the faces point inward and the equirectangular picture is not seen reversed from inside
    bmesh.ops.scale(bm, vec=(-1, 1, 1), verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    mat = bpy.data.materials.new("Panorama")
    mat.use_nodes, mat.use_backface_culling = True, True
    nodes = mat.node_tree.nodes
    nodes.clear()
    background = nodes.new("ShaderNodeBackground")  # exported as KHR_materials_unlit
    background.inputs["Color"].default_value = (1, 1, 1, 1)
    mat.node_tree.links.new(background.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    mesh.materials.append(mat)
    o = bpy.data.objects.new("Panorama", mesh)
    o.location = (0, 0, 1.7)
    bpy.context.scene.collection.objects.link(o)
    return o


def panorama_movie(path):
    """A synthetic equirectangular movie at the scene's frame rate, H.264 in BT.709, with a sound track that the
    packaging leaves out."""
    w, h = PANORAMA_SIZE
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error",
                    "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate={FPS}:duration={PANORAMA_SECONDS}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={PANORAMA_SECONDS}",
                    "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                    "-c:v", "libx264", "-profile:v", "main", "-g", str(FPS), "-c:a", "aac", "-b:a", "64k",
                    str(path)], check=True)


def build_scene(work_dir):
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = FPS, 1
    scene.frame_start, scene.frame_end = 1, SECONDS * FPS
    for name, location in CUBES.items():
        o = bpy.data.objects.new(name, cube_mesh(name))
        o.location = location
        scene.collection.objects.link(o)

    cam = bpy.data.objects.new("GuideCam", bpy.data.cameras.new("GuideCam"))
    cam.location = (0, 0, 1.7)
    scene.collection.objects.link(cam)
    for seconds, degrees in GUIDE:
        cam.rotation_euler = (math.radians(90), 0, math.radians(degrees))
        cam.keyframe_insert("rotation_euler", frame=frame(seconds))

    # the message runs along the line, from 28 to 36 s
    msg = bpy.data.objects["Message"]
    for seconds, location in ((28, (2, 4, 0.6)), (36, (4, 6, 0.6))):
        msg.location = location
        msg.keyframe_insert("location", frame=frame(seconds))

    ed = scene.sequence_editor_create()
    for channel, (lane, strips) in enumerate(LANES, start=1):
        ed.channels[channel].name = lane
        for name, a, b, do, what in strips:
            s = ed.strips.new_effect(name=name, type="COLOR", channel=channel, frame_start=frame(a),
                                     length=frame(b) - frame(a))
            s.mpeg_story.do = do
            if do == "emit":
                s.mpeg_story.event = what
            elif do == "viewport":
                s.mpeg_story.camera = bpy.data.objects[what]
            else:
                s.mpeg_story.target = bpy.data.objects[what]

    # the cut mark cue is added with the add-on's operator, for the active object at the current frame
    bpy.context.view_layer.objects.active = bpy.data.objects["Cut_Mark"]
    scene.frame_current = frame(36)
    bpy.ops.sequencer.mpeg_story_add_cue(do="show", seconds=24)
    added = ed.active_strip
    check(added is not None and added.mpeg_story.target == bpy.data.objects["Cut_Mark"], "operator adds a cue")
    check(added.left_handle == frame(36) and added.right_handle == frame(60), "operator cue frames")
    # channels 1-3 are busy until 60 s, channel 4 (Cable 2) is free from 36 s
    check(added.channel == 4, f"operator cue on the first free channel ({added.channel})")

    # soundtrack: a sound strip travels in the story as a media reference
    sound = work_dir / "soundtrack.mp3"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=60",
                    "-ac", "1", str(sound)], check=True)
    ed.strips.new_sound(name="Soundtrack", filepath=str(sound), channel=len(LANES) + 1, frame_start=1)

    # 360 video: a movie strip shown on the panorama sphere's material
    sphere = panorama_sphere()
    movie = work_dir / "panorama.mp4"
    panorama_movie(movie)
    pano = ed.strips.new_movie(name="Panorama", filepath=str(movie), channel=len(LANES) + 2, frame_start=1)
    pano.mpeg_story.material = sphere.active_material

    rules = scene.mpeg_story.rules
    for spec in RULES:
        r = rules.add()
        if spec["when"] == "tap":
            r.when, r.trigger = "tap", bpy.data.objects[spec["target"]]
        else:
            r.when, r.event = "event", spec["when"]
        r.condition = spec.get("if", "")
        r.set_state = next(iter(spec.get("set", {})), "")
        if "do" in spec:
            r.do, r.object = spec["do"], bpy.data.objects[spec["object"]]

    # renaming an object keeps its cues: they point to the object
    bpy.data.objects["Cable_3"].name = "Cable_C"


def check_export_errors(work_dir):
    ed = bpy.context.scene.sequence_editor
    broken = ed.strips.new_effect(name="broken", type="COLOR", channel=20, frame_start=1, length=10)
    broken.mpeg_story.do = "show"
    try:
        bpy.ops.export_scene.mpeg_story(filepath=str(work_dir / "broken" / "story.gltf"))
        refused = False
    except RuntimeError as e:
        refused = "no target" in str(e)
    check(refused, "a cue without target is refused")
    check(not (work_dir / "broken" / "story.gltf").exists(), "nothing is exported when the story is invalid")
    broken.mute = True  # muted strips are not cues

    # Blender shows one movie frame per scene frame: a movie at another frame rate would not be timed as it plays
    scene = bpy.context.scene
    scene.render.fps = 25
    try:
        bpy.ops.export_scene.mpeg_story(filepath=str(work_dir / "broken" / "story.gltf"))
        refused = False
    except RuntimeError as e:
        refused = "frame rate" in str(e)
    scene.render.fps = FPS
    check(refused, "a movie at another frame rate than the scene is refused")


def replay(timeline, doc):
    names = [n["name"] for n in doc["nodes"]]
    samples = timeline["tracks"][0]["samples"]
    roots = list(samples[0]["gltf"]["scenes"][0]["nodes"])
    states = [(samples[0]["t"], sorted(names[i] for i in roots))]
    for s in samples[1:]:
        for op in s["patch"]:
            if op["op"] == "remove":
                roots.pop(int(op["path"].rsplit("/", 1)[1]))
            else:
                roots.append(op["value"])
        states.append((s["t"], sorted(names[i] for i in roots)))
    return states


def check_story(out):
    for ext in ("gltf", "otio", "story.gltf", "timeline.json"):
        check((out / f"story.{ext}").is_file(), f"story.{ext} written")

    tl = otio.adapters.read_from_file(str(out / "story.otio"))
    check(tl.global_start_time == otio.opentime.RationalTime(1, FPS), "story starts at the scene's first frame")
    check(math.isclose(tl.duration().to_seconds(), SECONDS), f"story lasts the frame range ({tl.duration()})")
    cues = [c for c in tl.find_clips() if c.metadata.get("mpeg_story", {}).get("do")]
    check(len(cues) == 9, f"9 cues ({len(cues)})")
    check("broken" not in [c.name for c in tl.find_clips()], "muted strip not exported")
    targets = {c.metadata["mpeg_story"].get("target") for c in cues}
    check("Cable_C" in targets and "Cable_3" not in targets, "cue follows the renamed object")
    check([t.name for t in tl.tracks][:2] == ["Guide", "Gun"], "tracks named after the channels")
    sound = [c for c in tl.find_clips() if c.name == "Soundtrack"]
    check(len(sound) == 1 and isinstance(sound[0].media_reference, otio.schema.ExternalReference)
          and sound[0].media_reference.target_url.endswith("soundtrack.mp3"), "sound strip is a media reference")
    pano = [c for c in tl.find_clips() if c.name == "Panorama"]
    check(len(pano) == 1 and pano[0].media_reference.target_url.endswith("panorama.mp4")
          and dict(pano[0].metadata["mpeg_story"]) == {"video": {"material": "Panorama"}},
          "movie strip names the material it is shown on")
    if pano:
        r = pano[0].source_range
        check(r.start_time.to_seconds() == 0 and math.isclose(r.duration.to_seconds(), SECONDS),
              f"movie clip starts at the movie's start and is cut to the story ({r})")
    rules = json.loads(otio.adapters.write_to_string(tl))["metadata"]["mpeg_story"]["rules"]
    check(rules == RULES, f"rules exported ({rules})")

    doc = json.loads((out / "story.story.gltf").read_text())
    timeline = json.loads((out / "story.timeline.json").read_text())
    kinds = [t["type"] for t in timeline["tracks"]]
    check(kinds == ["mett", "float", "float"], f"tracks: scene updates and viewport pose ({kinds})")
    check(timeline["tracks"][0]["samples"][0]["gltf"] == doc, "first scene update is the glTF to play")
    states = replay(timeline, doc)
    for (t, got), (t_expected, expected) in zip(states, EXPECTED):
        check(math.isclose(t, t_expected) and got == expected, f"at {t_expected:g} s: {', '.join(expected)}")
    check(len(states) == len(EXPECTED), f"{len(EXPECTED)} scene updates ({len(states)})")

    rotation = {round(s["t"], 6): s["values"] for s in timeline["tracks"][2]["samples"]}
    for seconds, degrees in GUIDE[:-1]:
        # samples are rounded to 6 decimals; sampling without the start frame offset would be off by ~1e-3
        got, want = rotation[seconds], yaw(degrees)
        if got[3] * want[3] < 0:
            got = [-x for x in got]
        check(max(abs(a - b) for a, b in zip(got, want)) < 5e-6, f"viewport at {seconds} s looks {degrees} degrees ({got})")


def check_reload(work_dir):
    path = work_dir / "story.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.read_homefile(use_empty=True)
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    cue = scene.sequence_editor.strips["Cable 3"].mpeg_story
    check(cue.target is not None and cue.target.name == "Cable_C", "cue target survives save and reload")
    check(len(scene.mpeg_story.rules) == len(RULES) and scene.mpeg_story.rules[2].object.name == "Message",
          "rules survive save and reload")


def ops_of(gltf):
    g = gltf["extensions"]["KHR_interactivity"]["graphs"][0]
    return [g["declarations"][n["declaration"]]["op"] for n in g["nodes"]], g


def check_rules(work_dir):
    """The rules in each interactivity version, from the export operator."""
    docs = {}
    for version in ("mpeg", "khr", "hybrid"):
        out = work_dir / f"rules_{version}"
        bpy.ops.export_scene.mpeg_story(filepath=str(out / "story.gltf"), rules=version)
        docs[version] = json.loads((out / "story.story.gltf").read_text())
    names = [n["name"] for n in docs["mpeg"]["nodes"]]
    node = names.index

    mpeg = docs["mpeg"]
    problems = mpeg_problems(mpeg)
    check(not problems, f"mpeg: interactivity passes the checks {problems}")
    ext = mpeg["scenes"][0].get("extensions", {}).get("MPEG_scene_interactivity", {})
    check(len(ext.get("behaviors", [])) == 2, f"mpeg: the 2 rules without state are kept ({len(ext.get('behaviors', []))})")
    if len(ext.get("behaviors", [])) == 2:
        tapped = [ext["triggers"][b["triggers"][0]]["nodes"] for b in ext["behaviors"]]
        check(tapped == [[node("CommandPost")], [node("Gun_Xray")]], f"mpeg: tap triggers on the tapped nodes ({tapped})")
        paths = {t["userInputDescription"] for t in ext["triggers"]}
        check(paths == {"/user/hand/right/input/select/click"}, f"mpeg: taps are the OpenXR select click ({paths})")
        hide, play = (ext["actions"][b["actions"][0]] for b in ext["behaviors"])
        check(hide == {"type": 0, "nodes": [node("Cut_Mark")], "activationStatus": 1}, f"mpeg: hide action ({hide})")
        anim = mpeg["animations"][play.get("animation", 0)]
        check(play.get("type") == 3 and anim["channels"][0]["target"]["node"] == node("Message"),
              f"mpeg: play action starts the message animation ({play})")

    for version in ("khr", "hybrid"):
        doc = docs[version]
        problems = khr_problems(doc)
        check(not problems, f"{version}: interactivity passes the checks {problems}")
        ops, g = ops_of(doc)
        check([v["name"] for v in g.get("variables", [])] == ["cable1", "cable2"], f"{version}: one variable per state")
        selected = sorted(names[n["configuration"]["nodeIndex"]["value"][0]] for n, op in zip(g["nodes"], ops)
                          if op == "event/onSelect")
        check(selected == ["Cable_1", "Cable_2", "CommandPost", "Gun_Xray"], f"{version}: taps ({selected})")
        check(ops.count("flow/branch") == 2 and ops.count("variable/set") == 2, f"{version}: conditions and states")
        check(ops.count("animation/start") == 2 and ops.count("pointer/set") == 1, f"{version}: actions")
        selectable = sorted(n["name"] for n in doc["nodes"] if "KHR_node_selectability" in n.get("extensions", {}))
        check(selectable == selected, f"{version}: tapped nodes are selectable")
    rules = __import__("importlib").import_module(ADDON + ".story.rules")
    valid = ["/user/hand/right/input/select/click", "/user/hand/left/input/trigger/value", "/user/head/input/system/click"]
    invalid = ["/Touchscreen/press", "/Mouse/leftButton", "/user/hand/right/select/click", "user/hand/right/input/a"]
    check(all(map(rules.is_openxr_input, valid)) and not any(map(rules.is_openxr_input, invalid)),
          "OpenXR input paths are recognized")
    try:
        rules.convert({"nodes": [{"name": "a"}], "scenes": [{"nodes": [0]}]}, [{"when": "tap", "target": "a",
                      "do": "hide", "object": "a"}], {}, "mpeg", input_path="/Touchscreen/press")
        refused = False
    except rules.RulesError as e:
        refused = "OpenXR" in str(e)
    check(refused, "a tap input that is not an OpenXR path is refused")

    ops, g = ops_of(docs["khr"])
    delays = [n["values"]["duration"]["value"][0] for n, op in zip(g["nodes"], ops) if op == "flow/setDelay"]
    check(delays == [36.0], f"khr: line_cut scheduled at 36 s from the graph start ({delays})")
    ops, g = ops_of(docs["hybrid"])
    check("flow/setDelay" not in ops and [e.get("id") for e in g["events"]] == ["media/cue/line_cut"]
          and g["events"][0]["extras"]["mpeg_story"]["times"] == [36.0], "hybrid: line_cut is a media cue event")


def check_package(work_dir, out):
    python = os.environ.get("STORY_PACKAGE_PYTHON")
    if not python:
        print("  skip  packaging: set STORY_PACKAGE_PYTHON to a Python with gltf-mpeg-media")
        return
    run = subprocess.run([python, str(REPO / "tools" / "story_package.py"), str(out / "story.otio"),
                          str(out / "story.gltf"), "-o", "packaged"], capture_output=True, text=True)
    print(run.stdout, run.stderr, sep="")
    check(run.returncode == 0, "packaged with gltf-mpeg-media")
    if run.returncode:
        return
    g = json.loads((out / "packaged.gltf").read_text())
    ext = g["scenes"][0].get("extensions", {})
    check({"MPEG_scene_dynamic", "MPEG_viewport_recommended"} <= set(ext), "packaged scene is bound to its media")
    check((out / "packaged.mp4").stat().st_size > 0, "packaged.mp4 written")
    check_video(g, out)

    run = subprocess.run([python, str(REPO / "tools" / "story_package.py"), str(out / "story.otio"),
                          str(out / "story.gltf"), "-o", "packaged", "--rules", "all"], capture_output=True, text=True)
    print(run.stdout, run.stderr, sep="")
    check(run.returncode == 0, "packaged the three rules versions")
    if run.returncode:
        return
    docs = {v: json.loads((out / f"packaged.{v}.gltf").read_text()) for v in ("mpeg", "khr", "hybrid")}
    check(not mpeg_problems(docs["mpeg"]) and not khr_problems(docs["khr"]) and not khr_problems(docs["hybrid"]),
          "packaged versions pass the interactivity checks")
    for v, doc in docs.items():
        timeline = json.loads((out / f"packaged.{v}.timeline.json").read_text())
        check(timeline["tracks"][0]["samples"][0]["gltf"] == doc, f"{v}: first scene update holds the interactivity")
        tracks = doc["extensions"]["MPEG_media"]["media"][0]["alternatives"][0]["tracks"]
        check(len(tracks) == 4 and (out / f"packaged.{v}.poster.png").is_file(), f"{v}: the video is in its media")
    event = ops_of(docs["hybrid"])[1]["events"][0]
    media = docs["hybrid"]["scenes"][0]["extensions"]["MPEG_scene_dynamic"]["media"]
    check(event["extras"]["mpeg_story"].get("media") == media, "hybrid: cue events name the story media")


def check_video(g, out):
    """The 360 video: track 1 of the story's MP4, a planar YCbCr video texture on the panorama material."""
    media = g["extensions"]["MPEG_media"]["media"]
    tracks = media[0]["alternatives"][0]["tracks"]
    codecs = [t["codecs"] for t in tracks]
    check(len(media) == 1 and len(tracks) == 4 and codecs[0].startswith("avc1") and codecs[1:] == ["mett", "tacc", "tacc"],
          f"one media: the video, then the story's tracks ({codecs})")
    check(g["scenes"][0]["extensions"]["MPEG_scene_dynamic"].get("track") == 1, "scene updates are track 1 of the media")
    mat = next(m for m in g["materials"] if m["name"] == "Panorama")
    check("KHR_materials_unlit" in mat.get("extensions", {}) and not mat.get("doubleSided"),
          "panorama material is unlit and single-sided")
    tex = g["textures"][mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]]
    video = tex.get("extensions", {}).get("MPEG_texture_video", {})
    w, h = PANORAMA_SIZE
    check(video.get("format") == "VK_FORMAT_G8_B8_R8_3PLANE_420_UNORM" and (video.get("width"), video.get("height")) == (w, h),
          f"panorama material shows the video in planar YCbCr ({video})")
    accessor = g["accessors"][video.get("accessor", 0)]
    buffer = g["buffers"][g["bufferViews"][accessor["bufferView"]]["buffer"]]
    check(accessor["count"] == w * h * 3 // 2 and buffer["extensions"]["MPEG_buffer_circular"]["tracks"] == [0],
          "video accessor holds a 4:2:0 picture of track 0")
    ycbcr = g["samplers"][tex["sampler"]].get("extensions", {}).get("MPEG_sampler_YCbCr", {})
    check(ycbcr.get("ycbcrModel") == 2 and ycbcr.get("ycbcrRange") == 1, f"BT.709 narrow range conversion ({ycbcr})")
    poster = g["images"][tex["source"]]["uri"] if "source" in tex else None
    check(poster == "packaged.poster.png" and (out / poster).is_file(), f"first video frame as poster ({poster})")
    info = subprocess.run(["MP4Box", "-info", str(out / "packaged.mp4")], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout
    durations = re.findall(r"Media Duration (\d+):(\d+):([\d.]+)", info)
    seconds = [int(a) * 3600 + int(b) * 60 + float(c) for a, b, c in durations]
    check(len(seconds) == 4 and all(abs(x - SECONDS) < 0.1 for x in seconds),
          f"every track lasts the story: the {PANORAMA_SECONDS} s movie is cut ({seconds})")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    work_dir = Path(argv[0]) if argv else Path(tempfile.mkdtemp(prefix="mpeg_story_test_"))
    shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True)
    print(f"Blender {bpy.app.version_string}, work dir: {work_dir}")
    if ADDON not in bpy.context.preferences.addons:
        addon_utils.enable(ADDON, default_set=True, handle_error=None)
    check(hasattr(bpy.types.Strip, "mpeg_story"), "story module registered")

    build_scene(work_dir)
    check_export_errors(work_dir)
    out = work_dir / "export"
    bpy.ops.export_scene.mpeg_story(filepath=str(out / "story.gltf"))
    check_story(out)
    check_rules(work_dir)
    check_reload(work_dir)
    check_package(work_dir, out)

    print()
    if failures:
        print(f"{len(failures)} failure(s):")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)
    print("all story checks passed")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
