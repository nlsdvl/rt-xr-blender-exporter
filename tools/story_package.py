#!/usr/bin/env python3
"""Package a story: bind the media, build the timeline, mux it with GPAC, check the result.

    tools/story_package.py story.otio scene.gltf [-o NAME] [--rules mpeg|khr|hybrid|all] [--gpac DIR]

Writes, next to scene.gltf:
    NAME.gltf           the scene to play: MPEG_media, MPEG_scene_dynamic, MPEG_viewport_recommended
    NAME.mp4            timed metadata: track 1 'mett' (scene updates), tracks 2-3 'tacc' (viewport pose)
    NAME.timeline.json  the timeline that was muxed

With --rules, the story's rules become interactivity (see story/rules.py); `all` writes the three versions
side by side, NAME.mpeg.*, NAME.khr.* and NAME.hybrid.*, each with its own MP4.

The first scene update holds the whole document, so the media is bound before the timeline is built.
The bindings need the track list of an MP4 that does not exist yet: it is predicted from the timeline,
and the muxed file is probed and compared with the prediction.

Needs gltf-mpeg-media (rt-xr-content tools/gltf-mpeg-media, with sceneDynamic and viewportRecommended)
and the GPAC Python bindings.
"""
import argparse
import copy
import json
import os
import sys

from gltf_mpeg_media import gltf as G
from gltf_mpeg_media import timeline as T
from gltf_mpeg_media.chain import Packager
from gltf_mpeg_media.model import METADATA, MediaInfo, TrackInfo
from gltf_mpeg_media.package.gpac_mux import mux
from gltf_mpeg_media.probe import probe

from story_build import build as SB

# sample entry of each track type in story_build's timeline
FOURCC = {"mett": "mett", "float": "tacc"}


def predicted_info(uri, timeline):
    return MediaInfo(uri=uri, mime_type="application/mp4", tracks=[
        TrackInfo(METADATA, str(t["id"]), f"#track_ID={t['id']}", FOURCC[t["type"]]) for t in timeline["tracks"]])


def bind(doc, info, timeline, rate, loop):
    """Bind the media to `doc` (in place) for the tracks of `timeline`: mett -> sceneDynamic, float -> viewport."""
    types = [t["type"] for t in timeline["tracks"]]
    p = Packager(doc)
    m = p.add_media([info], name="story", autoplay=True, loop=loop)
    p.bind_scene_dynamic(m, track=types.index("mett"))
    if "float" in types:
        translation, rotation = [i for i, t in enumerate(types) if t == "float"]
        p.bind_viewport_recommended(name="story", translation=(m, translation), rotation=(m, rotation),
                                    update_rate=rate)


def package(story, gltf, name, gpac=None, rate=30, loop=False, rules=None, input_path=SB.R.DEFAULT_INPUT):
    folder = os.path.dirname(os.path.abspath(gltf))
    media = f"{name}.mp4"
    source = G.load(gltf)

    # 1. a dry build, without media, gives the track list
    _, dry, _ = SB.build(story, gltf, rate)
    info = predicted_info(media, dry)

    # 2. bind the media to the input scene, then build again so the first scene update holds the bindings
    bound = copy.deepcopy(source)
    bind(bound, info, dry, rate, loop)
    bound_path = os.path.join(folder, f"{name}.bound.gltf")
    G.save(bound, bound_path)
    try:
        doc, timeline, notes = SB.build(story, bound_path, rate, rules, input_path)
    finally:
        os.remove(bound_path)
    notes = [n for n in notes if "MPEG_scene_dynamic" not in n]

    # 3. mux and compare the MP4 with the prediction
    out = os.path.join(folder, media)
    mux(T.parse(timeline), out, gpac_path=gpac)
    written = probe(out, uri=media)
    if written.to_alternative() != info.to_alternative():
        raise SB.StoryError(f"{media}: the muxed tracks differ from the bindings:\n"
                            f"  bound   {info.to_alternative()}\n  written {written.to_alternative()}")

    G.save(doc, os.path.join(folder, f"{name}.gltf"))
    with open(os.path.join(folder, f"{name}.timeline.json"), "w", encoding="utf-8") as f:
        json.dump(timeline, f, indent=1)
    return timeline, notes


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("story")
    p.add_argument("gltf")
    p.add_argument("-o", "--name", help="output name, next to the glTF (default: <glTF name>.story)")
    p.add_argument("--gpac", help="GPAC source tree or install prefix (default: $GPAC_PATH, then the system GPAC)")
    p.add_argument("--rate", type=float, default=30, help="viewport samples per second")
    p.add_argument("--loop", action="store_true", help="loop the media")
    p.add_argument("--rules", choices=SB.R.VARIANTS + ("all",), help="convert the rules to interactivity")
    p.add_argument("--input", default=SB.R.DEFAULT_INPUT, help="MPEG user input of a tap (default: %(default)s)")
    a = p.parse_args()
    name = a.name or os.path.splitext(os.path.basename(a.gltf))[0] + ".story"
    versions = SB.R.VARIANTS if a.rules == "all" else [a.rules]
    for version in versions:
        out = f"{name}.{version}" if a.rules == "all" else name
        try:
            timeline, notes = package(a.story, a.gltf, out, a.gpac, a.rate, a.loop, version, a.input)
        except SB.StoryError as e:
            sys.exit(f"error: {e}")
        print(f"== {out}" + (f" ({version} rules)" if version else ""))
        for t in timeline["tracks"]:
            print(f"track {t['id']}: {t['type']}, {len(t['samples'])} samples, {t['duration']:g} s")
        for n in notes:
            print("note:", n)
        print(f"written {out}.gltf, {out}.mp4, {out}.timeline.json")


if __name__ == "__main__":
    main()
