#!/usr/bin/env python3
"""Package a story: bind the media, build the timeline, mux it with GPAC, check the result.

    tools/story_package.py story.otio scene.gltf [-o NAME] [--rules mpeg|khr|hybrid|all] [--gpac DIR]

Writes, next to scene.gltf:
    NAME.gltf           the scene to play: MPEG_media, MPEG_scene_dynamic, MPEG_viewport_recommended
    NAME.mp4            timed metadata: track 1 'mett' (scene updates), tracks 2-3 'tacc' (viewport pose)
    NAME.timeline.json  the timeline that was muxed

A movie strip shown on a material (the story's 360 video) goes in the same MP4, before the timed metadata:
track 1 is the video, and the story's tracks follow. One MPEG_media entry, so one file and one clock, carries
the video, the scene updates and the viewport: the cues stay on the picture. The video becomes an
MPEG_texture_video on the material's base color, by default in planar YCbCr 4:2:0 (the player converts it to RGB on
the GPU), with its first frame as poster (NAME.poster.png). The movie must start with the story and must not be
trimmed at its start; it is cut at the end of the story. Its audio is not packaged.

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
import shutil
import subprocess
import sys

from gltf_mpeg_media import gltf as G
from gltf_mpeg_media import timeline as T
from gltf_mpeg_media.chain import Packager
from gltf_mpeg_media.chain import VIDEO_FORMATS, YCBCR_MODELS
from gltf_mpeg_media.cli import extract_poster
from gltf_mpeg_media.model import METADATA, VIDEO, MediaInfo, ProbeError, TrackInfo
from gltf_mpeg_media.package import gpac_mux
from gltf_mpeg_media.package.gpac_mux import mux
from gltf_mpeg_media.probe import probe

from story_build import build as SB

# sample entry of each track type in story_build's timeline
FOURCC = {"mett": "mett", "float": "tacc"}


def predicted_info(uri, timeline):
    return MediaInfo(uri=uri, mime_type="application/mp4", tracks=[
        TrackInfo(METADATA, str(t["id"]), f"#track_ID={t['id']}", FOURCC[t["type"]]) for t in timeline["tracks"]])


DEFAULT_VIDEO_FORMAT = "VK_FORMAT_G8_B8_R8_3PLANE_420_UNORM"


def bind(doc, info, rate, loop, video=None, video_format=DEFAULT_VIDEO_FORMAT, ycbcr_model="709", poster=None):
    """Bind the media to `doc` (in place) for the tracks of `info`: video -> the material of `video`,
    mett -> sceneDynamic, tacc -> viewport."""
    codecs = [t.codecs if t.kind == METADATA else t.kind for t in info.tracks]
    p = Packager(doc)
    m = p.add_media([info], name="story", autoplay=True, loop=loop)
    if video is not None:
        p.bind_video(m, video["video"]["material"], track=codecs.index(VIDEO), fmt=video_format,
                     ycbcr_model=ycbcr_model, poster=poster)
    p.bind_scene_dynamic(m, track=codecs.index("mett"))
    viewport = [i for i, c in enumerate(codecs) if c == FOURCC["float"]]
    if viewport:
        translation, rotation = viewport
        p.bind_viewport_recommended(name="story", translation=(m, translation), rotation=(m, rotation),
                                    update_rate=rate)


def story_video(story):
    """The movie shown on a material, or None. One per story, starting with it, not trimmed at its start."""
    videos = [v for v in SB.read_media(story) if v.get("video")]
    if len(videos) > 1:
        raise SB.StoryError(f"several movies are shown on a material ({', '.join(v['name'] for v in videos)}): "
                            f"only one is packaged")
    if not videos:
        return None
    v = videos[0]
    if v["start"] > 0 or v["in"] > 0:
        # MP4Box cuts an in-point at a key frame plus an edit list: the video would not stay on story time
        raise SB.StoryError(f"movie '{v['name']}' must start with the story, from the start of its file "
                            f"(it starts at {v['start']:g} s, from {v['in']:g} s into the file)")
    if not os.path.isfile(v["url"]):
        raise SB.StoryError(f"movie '{v['name']}': {v['url']} not found")
    return v


def video_track(video):
    """The TrackInfo of the movie file's video track."""
    info = probe(video["url"], uri=os.path.basename(video["url"]))
    return info.track(VIDEO)[1]


def mux_story(timeline, out, gpac=None, video=None):
    """Mux `timeline` into `out`; with `video`, its video track first, cut at the end of the story."""
    if video is None:
        mux(T.parse(timeline), out, gpac_path=gpac)
        return
    mp4box = shutil.which("MP4Box")
    if mp4box is None:
        raise SB.StoryError("MP4Box not found: it combines the video with the story's tracks")
    metadata = out + ".metadata.mp4"
    mux(T.parse(timeline), metadata, gpac_path=gpac)
    track = video_track(video)
    if os.path.exists(out):
        os.remove(out)
    try:
        run = subprocess.run([mp4box, "-noprog", "-quiet",
                              "-add", f"{video['url']}#trackID={track.id}:dur={video['end'] - video['start']:g}",
                              "-add", metadata, "-new", out],
                             stdin=subprocess.DEVNULL, capture_output=True, text=True)
    finally:
        os.remove(metadata)
    if run.returncode or not os.path.exists(out):
        raise SB.StoryError(f"MP4Box could not combine the video with the story:\n{run.stdout}{run.stderr}")
    # the same dates as the timed metadata MP4: the output does not depend on when it was made
    gpac_mux._set_dates(out, gpac_mux._mp4_time(None))


def package(story, gltf, name, gpac=None, rate=30, loop=False, rules=None, input_path=SB.R.DEFAULT_INPUT,
            video_format=DEFAULT_VIDEO_FORMAT, ycbcr_model="709"):
    folder = os.path.dirname(os.path.abspath(gltf))
    media = f"{name}.mp4"
    out = os.path.join(folder, media)
    source = G.load(gltf)
    video = story_video(story)

    # 1. a dry build, without media, gives the track list: predicted for timed metadata alone, probed from a
    #    dry mux when the video comes first
    _, dry, _ = SB.build(story, gltf, rate)
    poster = None
    if video is None:
        info = predicted_info(media, dry)
    else:
        mux_story(dry, out, gpac, video)
        info = probe(out, uri=media)
        poster = f"{name}.poster.png"
        try:
            written = extract_poster(video["url"], video_track(video).id, folder)
        except ProbeError as e:
            raise SB.StoryError(f"movie '{video['name']}': {e}")
        os.replace(os.path.join(folder, written), os.path.join(folder, poster))

    # 2. bind the media to the input scene, then build again so the first scene update holds the bindings
    bound = copy.deepcopy(source)
    try:
        bind(bound, info, rate, loop, video, video_format, ycbcr_model, poster)
    except (ValueError, ProbeError) as e:
        raise SB.StoryError(str(e))
    bound_path = os.path.join(folder, f"{name}.bound.gltf")
    G.save(bound, bound_path)
    try:
        doc, timeline, notes = SB.build(story, bound_path, rate, rules, input_path)
    finally:
        os.remove(bound_path)
    notes = [n for n in notes if "MPEG_scene_dynamic" not in n]
    if video is not None:
        t = info.track(VIDEO)[1]
        notes.append(f"movie '{video['name']}' ({t.width}x{t.height}, {t.fps:g} fps) on material "
                     f"'{video['video']['material']}' as {video_format}: track 1 of {media}, poster {poster}")

    # 3. mux and compare the MP4 with the prediction
    mux_story(timeline, out, gpac, video)
    written = probe(out, uri=media)
    if written.to_alternative() != info.to_alternative():
        raise SB.StoryError(f"{media}: the muxed tracks differ from the bindings:\n"
                            f"  bound   {info.to_alternative()}\n  written {written.to_alternative()}")

    G.save(doc, os.path.join(folder, f"{name}.gltf"))
    with open(os.path.join(folder, f"{name}.timeline.json"), "w", encoding="utf-8") as f:
        json.dump(timeline, f, indent=1)
    return timeline, notes, written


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
    p.add_argument("--video-format", default=DEFAULT_VIDEO_FORMAT, choices=list(VIDEO_FORMATS),
                   help="MPEG_texture_video format of the movie (default: %(default)s)")
    p.add_argument("--ycbcr", default="709", choices=list(YCBCR_MODELS),
                   help="YCbCr to RGB conversion of a planar format, as the movie was encoded (default: %(default)s)")
    a = p.parse_args()
    name = a.name or os.path.splitext(os.path.basename(a.gltf))[0] + ".story"
    versions = SB.R.VARIANTS if a.rules == "all" else [a.rules]
    for version in versions:
        out = f"{name}.{version}" if a.rules == "all" else name
        try:
            timeline, notes, written = package(a.story, a.gltf, out, a.gpac, a.rate, a.loop, version, a.input,
                                      a.video_format, a.ycbcr)
        except SB.StoryError as e:
            sys.exit(f"error: {e}")
        print(f"== {out}" + (f" ({version} rules)" if version else ""))
        story_tracks = iter(timeline["tracks"])
        for i, t in enumerate(written.tracks, start=1):
            if t.kind == METADATA:
                s = next(story_tracks)
                print(f"track {i}: {t.codecs}, {len(s['samples'])} samples, {s['duration']:g} s")
            else:
                print(f"track {i}: {t.kind} {t.codecs}" + (f", {t.width}x{t.height} {t.fps:g} fps" if t.width else ""))
        for n in notes:
            print("note:", n)
        print(f"written {out}.gltf, {out}.mp4, {out}.timeline.json")


if __name__ == "__main__":
    main()
