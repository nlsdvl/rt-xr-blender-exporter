<h1 align="center">Blender Exporter</h1>
<p align="center">
  <img src="https://img.shields.io/badge/Status-Under_Development-yellow" alt="Under Development">
  <img src="https://img.shields.io/github/v/tag/5G-MAG/rt-xr-blender-exporter?label=version" alt="Version">
  <img src="https://img.shields.io/badge/License-5G--MAG%20Public%20License%20(v1.0)-blue" alt="License">
</p>

## Introduction
This Blender add-on adds support for [MPEG_* glTF extensions](https://github.com/KhronosGroup/glTF/tree/main/extensions/2.0/Vendor) to the built-in glTF exporter and importer.

Additional information can be found at: https://5g-mag.github.io/Getting-Started/pages/xr-media-integration-in-5g/

## Installing

The add-on requires Blender 4.5 LTS or later. It is tested with Blender 4.5 LTS and 5.3.

Blender [3.6 LTS and 4.2 LTS](https://www.blender.org/download/lts/) are supported by the [v1.1.0](https://github.com/5G-MAG/rt-xr-blender-exporter/tree/v1.1.0) release.

### Option A: install as an extension

Build the extension package from the add-on directory:

```
cd addons/io_scene_gltf2_mpeg
blender --command extension build
```

Then, in Blender: *Edit > Preferences > Get Extensions*, open the drop-down menu at the top right, choose *Install from Disk...* and select the `io_scene_gltf2_mpeg-<version>.zip` file.

### Option B: load the add-on from the git repository (development)

#### 1. Get the source code:

```
git clone https://github.com/5G-MAG/rt-xr-blender-exporter.git
```

#### 2. Add it to [Blender's script directories](https://docs.blender.org/manual/en/latest/editors/preferences/file_paths.html#script-directories):

- open `Edit > Preferences ...`
- on the left of the preferences panel, select the `File Paths` section. Check [documentation](https://docs.blender.org/manual/en/latest/editors/preferences/file_paths.html) for more information.
- find the `Script Directories` sub-section add the directory where the git repo was cloned to the list (rt-xr-blender-exporter).
- save the preferences

If the add-on isn't showing show up in the add-on list after this step, try reloading the scripts: 
- hit the *F3* key, type and select *reload scripts*.


#### 3. Enable the add-on

- open `Edit > Preferences ...`
- on the left of the preferences panel, select the `Add-ons` section. Check [documentation](https://docs.blender.org/manual/en/latest/editors/preferences/addons.html) for more information.
- find the 'rt-xr-blender-exporter' add-on.
- tick the checkbox to enable the add-on.

## Uninstalling

To uninstall, simply undo the installation steps. Make sure to disable only 'rt-xr-blender-exporter'.

/!\ **DO NOT remove Blender's built-in glTF add-on: 'Import-Export: glTF 2.0 format'** as it would remove support for gltf in blender.


## Using

This add-on [extends Blender's core glTF exporter and importer](https://docs.blender.org/manual/en/latest/addons/import_export/scene_gltf2.html#third-party-gltf-extensions).

### Exporting

To export, follow the usual glTF export procedure: *File > Export > glTF 2.0 (.glb/.gltf)*

Exporting MPEG_* extension can be enabled or disabled from the *MPEG Extensions* section of the export panel:

![export panel options](/doc/img/export-panel-options.jpg)

Comprehensive tutorials to add MPEG_* extensions are available at: [https://5g-mag.github.io/Getting-Started/pages/xr-media-integration-in-5g/tutorials/creating_test_assets.html](https://5g-mag.github.io/Getting-Started/pages/xr-media-integration-in-5g/tutorials/creating_test_assets.html)

### Importing

To import, follow the usual glTF import procedure: *File > Import > glTF 2.0 (.glb/.gltf)*

Importing MPEG_* extensions can be disabled from the *MPEG Extensions* section of the import panel. The import restores what the exporter writes:
- **MPEG_texture_video**: the video is loaded as a movie image in the material's image texture node
- **MPEG_audio_spatial**: nodes with an audio source are imported as *Speakers*, playing the audio media, with their distance parameters set. The scene's audio distance model is set from the attenuation function.
- **MPEG_anchor**: anchored nodes get their XR Anchoring configured, 2D marker nodes are imported as XR markers.

Media files (MPEG_media) are loaded from paths relative to the glTF file. Remote media (eg. `https://` URIs) are not imported.

### Story authoring (experimental)

A story changes the scene over time: objects shown and hidden, and a recommended viewport. It is authored in Blender's video sequencer and exported as [OpenTimelineIO](https://opentimelineio.readthedocs.io), then built into the timed tracks of `MPEG_scene_dynamic` and `MPEG_viewport_recommended`. It needs the OpenTimelineIO library that ships with Blender 5.3. Without it, the rest of the add-on works and story authoring is disabled.

1. **Cues.** In the sequencer sidebar, *Story* tab, *Add Cue* adds a strip at the current frame for the active object. The strip's start and length set when the cue applies, and how long. A cue can be:
   - **Show** or **Hide**: the target is visible, or hidden, while the strip lasts. Only objects without a parent can be targets.
   - **Viewport**: the animated camera, without a parent, is the recommended viewport.
   - **Emit**: a named event, for the rules.

   Any strip can be made a cue from the same panel. Muted strips are not exported. Movie and sound strips are exported as media references.
2. **Rules.** *Scene Properties > Story Rules* holds the interactivity rules: on a tap or an event, if a state is set, set a state and play, show or hide an object. They are exported with the story and converted to one of three versions, each with a report of what it keeps:
   - **MPEG**: `MPEG_scene_interactivity`. It has no state and no custom events, so rules with a condition, a state change or an event are dropped. Taps are written as the OpenXR input path `/user/hand/right/input/select/click`, as ISO/IEC 23090-14 requires for `userInputDescription`. The player binds it to the available device (touch, mouse or controller). Another OpenXR input path can be given with `--input`.
   - **KHR**: `KHR_interactivity`, with `KHR_node_selectability` and `KHR_node_visibility`. States are graph variables. Events are timed from when the graph starts, not from the media, and media can't be played.
   - **Hybrid**: the KHR graph, linked to the MPEG media by custom events. The player sends `media/cue/<name>` when the media reaches a cue and receives `media/play`. The cue times are in the event's `extras`. These events are a 5G-MAG convention, not part of either specification.
3. **360 video.** Add the panorama as a movie strip and set its *Video on* material in the *Story* tab: the material of an inward-facing sphere around the viewer, with a *Background* shader so that it is exported unlit (`KHR_materials_unlit`). The movie must start at the scene's first frame, from the start of its file, and the scene must run at the movie's frame rate, because the sequencer shows one movie frame per scene frame. The packaging puts the video in the story's MP4, before the scene updates and the viewport, and cuts it at the end of the story. One `MPEG_media` entry then carries them all, so the cues stay on the picture. The video becomes an `MPEG_texture_video` on the material's base color, by default in planar YCbCr 4:2:0 with BT.709 conversion (`--video-format`, `--ycbcr`), with its first frame as fallback image. The movie's audio is not packaged.
4. **Export.** *File > Export > MPEG Story* writes `<name>.gltf`, `<name>.otio`, and, when *Build story* is checked, `<name>.story.gltf` and `<name>.timeline.json`. Its *Rules* option chooses the version.
5. **Package.** `tools/story_package.py <name>.otio <name>.gltf [--rules mpeg|khr|hybrid|all]` binds the media and muxes the timeline with GPAC. With `all`, it writes the three versions side by side. It needs `gltf-mpeg-media` with the `sceneDynamic` and `viewportRecommended` bindings and the planar YCbCr video formats (rt-xr-content `tools/gltf-mpeg-media`), and `MP4Box` for a 360 video. `tools/story_build.py` runs the build step on its own.

The story starts at the scene's first frame and lasts until its last frame. Keep the media bound before the build, because the first scene update holds the whole glTF document.

## Development

See [status and roadmap](/doc/status-and-roadmap.md) for the current status, design notes and future work.

### Debugging

The [blender debugger for vscode](https://github.com/AlansCodeLog/blender-debugger-for-vscode) is a great way to debug blender addons and scripts.
The glTF-Blender-IO plugin provides a good [introduction](https://github.com/KhronosGroup/glTF-Blender-IO/blob/main/DEBUGGING.md) on using it.
The vscode plugin for Blender works well for debugging, it uses [debugpy](https://github.com/microsoft/debugpy).

### Testing

`tests/run_tests.sh` runs an export / import round-trip test in Blender's background mode. It requires [ffmpeg](https://ffmpeg.org/) to generate test media.

```
tests/run_tests.sh /path/to/blender
```

To test the add-on installed as an extension, set `MPEG_ADDON_MODULE` to the extension's module name (eg. `bl_ext.user_default.io_scene_gltf2_mpeg`) and run `tests/test_roundtrip.py` with a Blender profile where the extension is installed and enabled.

## Limitations

1. **Media MUST have a single track**. handling media tracks is not possible with Blender API only, third party libraries may be required (especialy to probe codecs). Another option is to add a panel for users to manually configure tracks assuming they know understand the tracks in their media (error prone).
2. The media mime type used in the video export is always 'video/mp4'
3. MPEG_texture_video's format is assumed to be sRGB and is exported as such
4. The [bpy.Type.Image(ID)](https://docs.blender.org/api/current/bpy.types.Image.html) API is missing informations that are needed to implement *MPEG_texture_video*:
    - there is no way to identify which track of a media is being used, therefore the add-on currently assumes there is only one track per media
    - the framerates involved in decoding a media are not exposed. As Blender renders video textures at the scene's output framerate, currently that value is used to set the timed accessor's *suggestedUpdateRate*
5. when export fails because of invalid input (eg. stereo audio, invalid attenuation model ...) there is no easy to clear error message. It exports gltf but without the extensions.
6. Video textures are exported without a fallback image (the texture has no `source`). Blender's glTF exporter can't encode movie images and logs `Error while saving image` for each of them: this error is expected and can be ignored.
7. Only one audio source per node is imported.

## License

Licensed under the License terms and conditions for use, reproduction, and distribution of 5G-MAG Public License v1.0 (the “License”).

You may not use this file except in compliance with the License. You may obtain a copy of the License at https://www.5g-mag.com/license .

Unless required by applicable law or agreed to in writing, software distributed under the License is distributed on an “AS IS” BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the License for the specific language governing permissions and limitations under the License.
