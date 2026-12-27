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
The scene's sequencer as an OpenTimelineIO timeline.

Each sequencer channel with a strip in the scene's frame range is a track. A strip with a cue is a clip
carrying metadata["mpeg_story"]; a movie or sound strip is a clip referencing its file, so that the
panorama and the soundtrack travel with the story. A movie shown on a material carries
metadata["mpeg_story"]["video"] = {"material": <name>}, and its source range starts at the strip's in-point in
the movie. Other strips, and muted strips, are gaps.
The timeline starts at the scene's first frame (global_start_time) and every track lasts to its last frame.
The rules are in the timeline's metadata["mpeg_story"]["rules"].
"""

import os

import bpy
import opentimelineio as otio
from opentimelineio.opentime import RationalTime, TimeRange

KEY = "mpeg_story"


class StoryExportError(ValueError):
    pass


def fps(scene):
    return scene.render.fps / scene.render.fps_base


def cue_metadata(strip):
    cue = strip.mpeg_story
    if cue.do == "NONE":
        return None
    if cue.do == "emit":
        if not cue.event:
            raise StoryExportError(f"strip '{strip.name}': an emit cue needs an event name")
        return {"do": "emit", "event": cue.event}
    target = cue.target_object()
    if target is None:
        raise StoryExportError(f"strip '{strip.name}': the {cue.do} cue has no target")
    return {"do": cue.do, "target": target.name}


def rule_metadata(rule, index):
    if rule.when == "tap":
        if rule.trigger is None:
            raise StoryExportError(f"rule {index + 1}: a tap rule needs a trigger object")
        out = {"when": "tap", "target": rule.trigger.name}
    else:
        if not rule.event:
            raise StoryExportError(f"rule {index + 1}: an event rule needs an event name")
        out = {"when": rule.event}
    if rule.condition:
        out["if"] = rule.condition
    if rule.set_state:
        out["set"] = {rule.set_state: True}
    if rule.do != "NONE":
        if rule.object is None:
            raise StoryExportError(f"rule {index + 1}: '{rule.do}' needs an object")
        out["do"] = rule.do
        out["object"] = rule.object.name
    if len(out) == (2 if rule.when == "tap" else 1):
        raise StoryExportError(f"rule {index + 1}: it neither sets a state nor does anything")
    return out


def video_metadata(strip, rate):
    material = strip.mpeg_story.material if strip.type == "MOVIE" else None
    if material is None:
        return None
    if abs(strip.fps - rate) > 1e-3:
        # the sequencer shows one movie frame per scene frame: the story would not be timed as the video plays
        raise StoryExportError(f"strip '{strip.name}': the movie runs at {strip.fps:g} fps and the scene at {rate:g} fps;"
                               f" set the scene's frame rate to the movie's")
    return {"video": {"material": material.name}}


def media_reference(strip):
    path = None
    if strip.type == "MOVIE":
        path = strip.filepath
    elif strip.type == "SOUND" and strip.sound is not None:
        path = strip.sound.filepath
    if not path:
        return None
    return otio.schema.ExternalReference(target_url=os.path.abspath(bpy.path.abspath(path)))


def story_timeline(scene):
    """Returns (timeline, notes)."""
    ed = scene.sequence_editor
    rate = fps(scene)
    first, last = scene.frame_start, scene.frame_end + 1  # last: exclusive
    notes = []
    tl = otio.schema.Timeline(scene.name, global_start_time=RationalTime(first, rate))
    span = lambda a, b: TimeRange(RationalTime(0, rate), RationalTime(b - a, rate))

    # top-level strips only: the channels of strips inside a meta strip are relative to it
    strips = [s for s in (ed.strips if ed else []) if s.type != "META"]
    if ed and len(strips) != len(ed.strips):
        notes.append("meta strips are ignored: cues inside them are not exported")
    for channel in sorted({s.channel for s in strips}):
        in_channel = sorted((s for s in strips if s.channel == channel), key=lambda s: s.left_handle)
        clips = []
        for s in in_channel:
            meta = None if s.mute else cue_metadata(s)
            video = None if s.mute else video_metadata(s, rate)
            if video:
                meta = {**(meta or {}), **video}
            ref = None if s.mute else media_reference(s)
            if meta is None and ref is None:
                continue
            a, b = max(s.left_handle, first), min(s.right_handle, last)
            if b <= a:
                notes.append(f"strip '{s.name}' is outside the scene's frame range: ignored")
                continue
            if (a, b) != (s.left_handle, s.right_handle):
                notes.append(f"strip '{s.name}' is cut to the scene's frame range")
            clip = otio.schema.Clip(s.name, source_range=span(a, b), metadata={KEY: meta} if meta else {})
            if ref is not None:
                # a media clip starts at its in-point in the file (in scene frames: one movie frame per frame)
                clip.source_range = TimeRange(RationalTime(a - s.frame_start, rate), RationalTime(b - a, rate))
            if ref is not None:
                clip.media_reference = ref
            clips.append((a, b, clip))
        if not clips:
            continue
        name = ed.channels[channel].name if channel < len(ed.channels) else f"Channel {channel}"
        track, at = otio.schema.Track(name), first
        for a, b, clip in clips:
            if a > at:
                track.append(otio.schema.Gap(source_range=span(at, a)))
            track.append(clip)
            at = b
        if at < last:
            track.append(otio.schema.Gap(source_range=span(at, last)))
        tl.tracks.append(track)

    if not any(c.metadata.get(KEY) for c in tl.find_clips()):
        raise StoryExportError("the sequencer has no cue: set a story action on at least one strip")
    tl.metadata[KEY] = {"rules": [rule_metadata(r, i) for i, r in enumerate(scene.mpeg_story.rules)]}
    if scene.render.fps_base != 1:
        # the glTF exporter computes animation times as frame / (fps * fps_base)
        notes.append(f"frame rate {rate:g}: the glTF exporter does not time animations the same way "
                     f"for fractional rates, the viewport may drift")
    return tl, notes


def write(scene, path):
    tl, notes = story_timeline(scene)
    otio.adapters.write_to_file(tl, path)
    return notes
