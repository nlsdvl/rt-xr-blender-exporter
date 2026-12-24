"""
Story authoring test: cues as sequencer strips and rules in Blender, exported to glTF + OpenTimelineIO, built
into the timeline that gltf-mpeg-media packages, and packaged when gltf-mpeg-media is available.

Runs inside Blender, see tests/run_tests.sh:
    blender -b --factory-startup --python-exit-code 1 --python tests/test_story.py -- <work dir>

Packaging is checked when STORY_PACKAGE_PYTHON names a Python with gltf-mpeg-media (rt-xr-content
tools/gltf-mpeg-media, with sceneDynamic and viewportRecommended) and OpenTimelineIO. GPAC_PATH is passed on.

Requires ffmpeg to generate the soundtrack.
"""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import addon_utils
import bpy
import opentimelineio as otio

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
# operator; Cable_3 is renamed before export
EXPECTED = [
    (0, ["CommandPost", "GuideCam", "Gun_Solid"]),
    (8, ["CommandPost", "GuideCam", "Gun_Xray"]),
    (14, ["Cable_1", "CommandPost", "GuideCam", "Gun_Xray"]),
    (18, ["Cable_1", "Cable_2", "CommandPost", "GuideCam", "Gun_Xray"]),
    (22, ["Cable_1", "Cable_2", "Cable_C", "CommandPost", "GuideCam", "Gun_Xray"]),
    (28, ["Cable_1", "Cable_2", "Cable_C", "CommandPost", "GuideCam", "Gun_Xray", "Message"]),
    (36, ["Cable_1", "Cable_C", "CommandPost", "Cut_Mark", "GuideCam", "Gun_Xray"]),
]

RULES = [
    {"when": "tap", "target": "Cable_1", "set": {"cable1": True}},
    {"when": "tap", "target": "Cable_2", "if": "cable1", "set": {"cable2": True}},
    {"when": "line_cut", "if": "cable2", "do": "play", "object": "Message"},
]


def cube_mesh(name):
    m = bpy.data.meshes.new(name)
    v = [(x, y, z) for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    m.from_pydata(v, [], f)
    return m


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
    cues = [c for c in tl.find_clips() if c.metadata.get("mpeg_story")]
    check(len(cues) == 9, f"9 cues ({len(cues)})")
    check("broken" not in [c.name for c in tl.find_clips()], "muted strip not exported")
    targets = {c.metadata["mpeg_story"].get("target") for c in cues}
    check("Cable_C" in targets and "Cable_3" not in targets, "cue follows the renamed object")
    check([t.name for t in tl.tracks][:2] == ["Guide", "Gun"], "tracks named after the channels")
    sound = [c for c in tl.find_clips() if c.name == "Soundtrack"]
    check(len(sound) == 1 and isinstance(sound[0].media_reference, otio.schema.ExternalReference)
          and sound[0].media_reference.target_url.endswith("soundtrack.mp3"), "sound strip is a media reference")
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
    check(len(scene.mpeg_story.rules) == 3 and scene.mpeg_story.rules[2].object.name == "Message",
          "rules survive save and reload")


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
