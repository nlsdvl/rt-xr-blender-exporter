# Copyright (c) 2026 Nils Duval - MotionSpell
# Licensed under the License terms and conditions for use, reproduction,
# and distribution of 5GMAG software (the “License”).
# You may not use this file except in compliance with the License.
# You may obtain a copy of the License at https://www.5g-mag.com/license .
# Unless required by applicable law or agreed to in writing, software distributed under the License is
# distributed on an “AS IS” BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and limitations under the License.

"""Build gltf-mpeg-media timeline tracks from an OpenTimelineIO story and a glTF scene.

    tools/story_build.py story.otio scene.gltf -o out.gltf -t story.timeline.json

Plain Python and OpenTimelineIO, no bpy: the add-on runs it after exporting a story, and
tools/story_build.py runs it from the command line.

Clips carry metadata["mpeg_story"] = {"do": ..., "target": <node name>, "event": <name>}:
    show      the target is visible while the clip lasts, hidden otherwise      -> 'mett' patches
    hide      the target is hidden while the clip lasts, visible otherwise      -> 'mett' patches
    viewport  the animated camera node is the recommended viewport              -> two 'tacc' tracks
    emit      a named event, for interactivity                                  -> reported, no track
Clips without a "do" (panorama, sound) are not cues: read_media lists the clips that reference a file. Timeline metadata["mpeg_story"]["rules"]
are converted to MPEG, KHR or hybrid interactivity when a rules version is given (see rules.py), and
only reported otherwise.

Story time 0 is the timeline's global_start_time (the first frame of the Blender scene), while glTF
animation times count from frame 0: the camera animation is sampled with that offset.

The first scene update holds the whole output document, so bind the media (MPEG_media,
MPEG_scene_dynamic) to the input scene first and do not edit the output glTF afterwards.
"""
import argparse, base64, copy, json, math, os, struct, sys
import opentimelineio as otio

try:
    from . import rules as R
except ImportError:  # loaded by path (tools/story_build.py): load the sibling module the same way
    import importlib.util
    _spec = importlib.util.spec_from_file_location("mpeg_story_rules", os.path.join(os.path.dirname(__file__), "rules.py"))
    R = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(R)

KEY = "mpeg_story"


class StoryError(ValueError):
    pass


def plain(value):
    """OpenTimelineIO metadata as plain Python data: its containers do not outlive their timeline."""
    from collections.abc import Mapping, Sequence
    if isinstance(value, Mapping):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, str):
        return [plain(v) for v in value]
    return value


def read_story(path):
    tl = otio.adapters.read_from_file(path)
    cues = []
    for track in tl.tracks:
        for clip in track.find_clips():
            meta = clip.metadata.get(KEY)
            if not meta or "do" not in meta:
                continue
            r = clip.transformed_time_range(clip.trimmed_range(), tl.tracks)
            start = r.start_time.to_seconds()
            cues.append({"name": clip.name, "start": round(start, 6),
                         "end": round(start + r.duration.to_seconds(), 6), **plain(meta)})
    cues.sort(key=lambda c: (c["start"], c["name"]))
    rules = plain(tl.metadata.get(KEY, {}).get("rules", []))
    offset = tl.global_start_time.to_seconds() if tl.global_start_time is not None else 0.0
    return cues, rules, tl.duration().to_seconds(), offset


def read_media(path):
    """The clips that reference a file: [{"name", "url", "start", "end", "in", **metadata["mpeg_story"]}], times in
    story seconds, "in" the clip's in-point in its file. A movie shown on a material has "video": {"material"}."""
    tl = otio.adapters.read_from_file(path)
    media = []
    for track in tl.tracks:
        for clip in track.find_clips():
            ref = clip.media_reference
            if not isinstance(ref, otio.schema.ExternalReference) or not ref.target_url:
                continue
            r = clip.transformed_time_range(clip.trimmed_range(), tl.tracks)
            start = r.start_time.to_seconds()
            meta = {k: v for k, v in plain(clip.metadata.get(KEY, {})).items() if k not in ("do", "target", "event")}
            media.append({"name": clip.name, "url": ref.target_url, "start": round(start, 6),
                          "end": round(start + r.duration.to_seconds(), 6),
                          "in": round(clip.trimmed_range().start_time.to_seconds(), 6), **meta})
    media.sort(key=lambda m: (m["start"], m["name"]))
    return media


def node_index(doc, name):
    found = [i for i, n in enumerate(doc["nodes"]) if n.get("name") == name]
    if len(found) != 1:
        raise StoryError(f"target '{name}': {len(found)} glTF nodes have this name, exactly one is needed")
    return found[0]


def visibility(doc, scene, cues, duration):
    """{node: [(start, end, visible_during)]}, checked for conflicts."""
    spans = {}
    for c in cues:
        if c["do"] not in ("show", "hide"):
            continue
        n = node_index(doc, c.get("target"))
        if n not in doc["scenes"][scene]["nodes"]:
            raise StoryError(f"cue '{c['name']}': '{c['target']}' is not a root node of the scene; "
                             "only root nodes can be shown or hidden")
        spans.setdefault(n, []).append((c["start"], min(c["end"], duration), c["do"] == "show", c["name"]))
    for n, s in spans.items():
        if len({v for *_, v, _ in s}) > 1:
            raise StoryError(f"'{doc['nodes'][n]['name']}' has both show and hide cues: use one kind")
    return spans


def is_visible(spans, t):
    inside = any(a <= t < b for a, b, *_ in spans)
    return inside if spans[0][2] else not inside


def build_updates(doc, scene, spans, duration):
    """Returns (initial document, patch samples). Patches only edit the list of root nodes, so no index moves."""
    first = copy.deepcopy(doc)
    roots = [n for n in doc["scenes"][scene]["nodes"] if n not in spans or is_visible(spans[n], 0)]
    first["scenes"][scene]["nodes"] = list(roots)
    path, samples = f"/scenes/{scene}/nodes", []
    for t in sorted({x for s in spans.values() for a, b, *_ in s for x in (a, b) if 0 < x < duration}):
        patch = []
        for n in [n for n in roots if n in spans and not is_visible(spans[n], t)]:
            patch.append({"op": "remove", "path": f"{path}/{roots.index(n)}"})
            roots.remove(n)
        for n in [n for n in spans if n not in roots and is_visible(spans[n], t)]:
            patch.append({"op": "add", "path": f"{path}/-", "value": n})
            roots.append(n)
        if patch:
            samples.append({"t": t, "patch": patch})
    return first, samples


def accessor(doc, folder, index):
    a = doc["accessors"][index]
    if a["componentType"] != 5126 or "sparse" in a:
        raise StoryError("camera animation: only plain float accessors are supported")
    width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
    view = doc["bufferViews"][a["bufferView"]]
    uri = doc["buffers"][view["buffer"]]["uri"]
    if uri.startswith("data:"):
        data = base64.b64decode(uri.split(",", 1)[1])
    else:
        with open(os.path.join(folder, uri), "rb") as f:
            data = f.read()
    base, stride = view.get("byteOffset", 0) + a.get("byteOffset", 0), view.get("byteStride", 4 * width)
    return [struct.unpack_from(f"<{width}f", data, base + i * stride) for i in range(a["count"])]


def slerp(a, b, u):
    d = sum(x * y for x, y in zip(a, b))
    if d < 0:
        b, d = [-x for x in b], -d
    if d > 0.9995:
        q = [x + (y - x) * u for x, y in zip(a, b)]
    else:
        w = math.acos(d)
        q = [(math.sin((1 - u) * w) * x + math.sin(u * w) * y) / math.sin(w) for x, y in zip(a, b)]
    norm = math.sqrt(sum(x * x for x in q))
    return [x / norm for x in q]


def sample(keys, values, mode, t, rotation):
    if t <= keys[0]:
        return list(values[0])
    if t >= keys[-1]:
        return list(values[-1])
    i = max(k for k in range(len(keys)) if keys[k] <= t)
    if mode == "STEP":
        return list(values[i])
    u = (t - keys[i]) / (keys[i + 1] - keys[i])
    if rotation:
        return slerp(values[i], values[i + 1], u)
    return [x + (y - x) * u for x, y in zip(values[i], values[i + 1])]


def build_viewport(doc, folder, cue, duration, rate, offset=0.0):
    n = node_index(doc, cue.get("target"))
    if any(n in p.get("children", []) for p in doc["nodes"]):
        raise StoryError(f"camera '{cue['target']}' has a parent: unparent it, its animation must be in scene space")
    curves = {}
    for anim in doc.get("animations", []):
        for ch in anim["channels"]:
            if ch["target"].get("node") == n and ch["target"]["path"] in ("translation", "rotation"):
                s = anim["samplers"][ch["sampler"]]
                mode = s.get("interpolation", "LINEAR")
                if mode == "CUBICSPLINE":
                    raise StoryError("camera animation: export with sampled (linear) keyframes, not cubic splines")
                if ch["target"]["path"] in curves:
                    raise StoryError(f"camera '{cue['target']}' is animated by more than one animation")
                curves[ch["target"]["path"]] = ([k[0] for k in accessor(doc, folder, s["input"])],
                                                accessor(doc, folder, s["output"]), mode)
    if not curves:
        raise StoryError(f"camera '{cue['target']}' has no animation in the glTF")
    tracks = []
    for path, rest in (("translation", [0, 0, 0]), ("rotation", [0, 0, 0, 1])):
        rows = []
        for i in range(max(1, math.ceil(duration * rate - 1e-9))):
            t = i / rate
            v = sample(*curves[path], t + offset, path == "rotation") if path in curves else doc["nodes"][n].get(path, rest)
            rows.append({"t": t, "values": [round(x, 6) for x in v]})
        tracks.append({"type": "float", "duration": duration, "samples": rows})
    return tracks


def build(story, gltf, rate=30, rules_version=None, input_path=R.DEFAULT_INPUT):
    """Returns (glTF to play, timeline, notes). `rules_version`: None, or one of rules.VARIANTS."""
    cues, rules, duration, offset = read_story(story)
    with open(gltf, encoding="utf-8") as f:
        doc = json.load(f)
    scene, notes = doc.get("scene", 0), []
    unknown = {c["do"] for c in cues} - {"show", "hide", "viewport", "emit"}
    if unknown:
        raise StoryError(f"unknown action(s): {', '.join(sorted(unknown))}")
    if rules_version:
        # before the scene updates are built: the first one holds the whole document
        events = {}
        for c in cues:
            if c["do"] == "emit":
                events.setdefault(c.get("event"), []).append(c["start"])
        try:
            notes += R.convert(doc, rules, events, rules_version, scene, input_path)
        except R.RulesError as e:
            raise StoryError(f"rules: {e}") from None
    first, patches = build_updates(doc, scene, visibility(doc, scene, cues, duration), duration)
    tracks = [{"type": "mett", "duration": duration, "samples": [{"t": 0, "gltf": first}, *patches]}]
    if "MPEG_scene_dynamic" not in first["scenes"][scene].get("extensions", {}):
        notes.append("the scene has no MPEG_scene_dynamic yet: bind the media, then build again")
    views = [c for c in cues if c["do"] == "viewport"]
    if len(views) > 1:
        raise StoryError("only one viewport cue is supported")
    if views:
        tracks += build_viewport(doc, os.path.dirname(os.path.abspath(gltf)), views[0], duration, rate, offset)
        if views[0]["start"] > 0 or views[0]["end"] < duration:
            notes.append("the viewport cue does not span the story: the pose tracks still do")
    if rules and not rules_version:
        notes += [f"event '{c.get('event')}' at {c['start']:g} s: not packaged" for c in cues if c["do"] == "emit"]
        notes.append(f"{len(rules)} rule(s): not packaged, choose a rules version ({', '.join(R.VARIANTS)})")
    for i, t in enumerate(tracks, 1):
        t["id"] = i
    return first, {"tracks": tracks}, notes


def build_files(story, gltf, output, timeline_path, rate=30, rules_version=None, input_path=R.DEFAULT_INPUT):
    """build(), then write the glTF to play and the timeline. Returns (timeline, notes)."""
    if os.path.dirname(os.path.abspath(gltf)) != os.path.dirname(os.path.abspath(output)):
        raise StoryError("write the output next to the input glTF, its relative links stay valid that way")
    doc, timeline, notes = build(story, gltf, rate, rules_version, input_path)
    for path, data in ((output, doc), (timeline_path, timeline)):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
    return timeline, notes


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("story"); p.add_argument("gltf")
    p.add_argument("-o", "--output", required=True, help="glTF to play (initially hidden nodes removed from the scene)")
    p.add_argument("-t", "--timeline", required=True, help="timeline for 'gltf-mpeg-media package'")
    p.add_argument("--rate", type=float, default=30, help="viewport samples per second")
    p.add_argument("--rules", choices=R.VARIANTS, help="convert the rules to this interactivity version")
    p.add_argument("--input", default=R.DEFAULT_INPUT, help="MPEG user input of a tap (default: %(default)s)")
    a = p.parse_args()
    try:
        timeline, notes = build_files(a.story, a.gltf, a.output, a.timeline, a.rate, a.rules, a.input)
    except StoryError as e:
        sys.exit(f"error: {e}")
    for t in timeline["tracks"]:
        print(f"track {t['id']}: {t['type']}, {len(t['samples'])} samples, {t['duration']:g} s")
    for n in notes:
        print("note:", n)


if __name__ == "__main__":
    main()
