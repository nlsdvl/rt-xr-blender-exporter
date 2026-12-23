# Status and roadmap

Status of the add-on after the Blender 5.x update and the addition of import support, and candidates for future work.

Last updated: 2026-12-21. The changes described here were made on top of commit `1ecb6fc` (`development` branch).

## Current status

| | |
|---|---|
| Add-on version | 2.0.0 (dropping Blender 3.6 is a breaking change; the version number is still to be confirmed at release) |
| Minimum Blender version | 4.5 LTS |
| Tested with | 4.5.17 LTS and 5.3.1 on macOS arm64, in background mode |
| Export and import | MPEG_media, MPEG_buffer_circular, MPEG_accessor_timed, MPEG_texture_video, MPEG_audio_spatial, MPEG_anchor |

The round-trip test (`tests/run_tests.sh`) passes on both versions. It was also run with the add-on installed as an extension on 5.3.1, before the last changes (minimum version, `extras` cleanup, 2.0.0 version number).

### To do before releasing

- [ ] **Check the UI by hand.** The export and import dialog sections, the XR Anchoring object panel and the Image Markers panel have not been drawn since the update: background mode can't show them.
- [ ] **Check exported files in the player**, in particular:
  - Audio buffers are about half their previous size. A padding bug stored each 4-byte float sample in 8 bytes.
  - Video textures have no image `source`.
- [ ] Rebuild the extension package and run the test against it.
- [ ] Confirm the version number. It is set in both `__init__.py` (`bl_info`) and `blender_manifest.toml`.

## What changed

- **Blender compatibility.** Imports of the glTF add-on's internal modules are grouped in `compat.py`. Export options use the glTF add-on's current panel mechanism.
- **Packaging.** `blender_manifest.toml` allows building and installing the add-on as an extension.
- **Import** (`imp/mpeg_import.py`). Videos are loaded as movie images, audio sources become speakers, and anchors and 2D markers are restored.
- **Video texture export.** The add-on creates the texture itself when Blender's exporter drops it (see below).
- **Anchors.** The `aligned` property is exported. The marker menu and the application ID field work from the panel code, and the remaining anchor options are shown.
- **Export state.** The media list no longer carries over from one export to the next, and the add-on's own properties are no longer written to `extras`.
- **Tests.** `tests/test_roundtrip.py` exports a scene, imports it, exports it again and compares the results.

## Design notes

Findings that explain choices in the code.

- **Why not Blender 4.2?** Its glTF exporter raises an uncaught exception on movie images, so any scene with a video texture fails to export. In 4.5 the error is caught.
- **Why add video textures from `gather_material_hook`?** The glTF exporter saves a copy of the image to a temporary file, which writes nothing for movies. It logs `Error while saving image` and drops the texture before `gather_texture_hook` is called. `gather_texture_hook` is kept in case this is fixed in Blender.
- **Why rewrite buffer indices after export?** The glTF exporter assumes its binary buffer has index 0, but the media buffers come first. See `_fix_up_buffer_references`.
- **Why replace empties with speakers on import?** The glTF importer creates an empty for nodes without a mesh, and Blender objects can't change type.
- **Marker nodes** are exported outside the scene hierarchy. The importer still creates them, as it handles nodes that belong to no scene.
- **Node order** can change between exports, so tests must compare markers by node name rather than by index.

## Future work

Suggested order: marker references and error reporting, then CI, then the rest according to need.

### 1. Silent failures

- [ ] **Marker references.** `trackable_marker_node_name` is a dynamic enum, which Blender stores as a position in the list. Adding or removing markers can silently change the marker an anchor points to. Use a `PointerProperty` to the marker object, and decide how to migrate existing `.blend` files.
- [ ] **Error reporting.** Invalid input (stereo audio, missing marker, unsupported image) drops the extension with only a console message, or none. Show these errors to the user, for example with the glTF add-on's logger (`popup=True`) or a check listing the problems before export.
- [ ] **Video properties.** `suggestedUpdateRate` is the scene frame rate and the MIME type is always `video/mp4`. Read the real values; `bpy.types.MovieClip` exposes the frame rate (to be tried).
- [ ] **Audio properties.** The codec is selected by hand and sets the sample rate. `aud.Sound.specs` should give the real sample rate and channels (to be tried). `aud` could also convert stereo to mono.
- [ ] **Media name collisions.** Media are copied by file name, so two files with the same name in different directories overwrite each other.

### 2. Export and import coverage

- [ ] **Fallback image for video textures.** `image.save_render()` works on a movie frame in background mode, so the current frame could be exported as the texture `source`.
- [ ] **Video texture mapping.** Textures added by `gather_material_hook` always use the first UV map and the default sampler. UV map selection, texture transforms and wrap modes are lost.
- [ ] **Video texture slots.** Only the base color and emission inputs of the Principled BSDF are supported, and node groups are not searched. Emission has no test.
- [ ] **Media settings.** `autoplay` and `loop` are always true. Expose them with `controls` and the start and end times, and restore them on import.
- [ ] **Audio.** Map speaker volume to `pregain`, support the listener and reverbs, and import more than one source per node.
- [ ] **Anchors.** Support 3D markers, actions and light.
- [ ] **Other MPEG extensions**, such as scene interactivity, depending on what the player supports.
- [ ] **Remote media.** Offer to download them on import.

### 3. Tests and CI

- [ ] Run `tests/run_tests.sh` on pull requests with Blender 4.5 LTS and the latest release. This would catch changes in the glTF add-on's internal modules.
- [ ] Validate exported files with the Khronos glTF-Validator, and the MPEG extensions with their JSON schemas.
- [ ] Test real GLB files. The current "GLB" check actually exports `GLTF_SEPARATE` and only verifies that the media file is copied.
- [ ] Test missing media, remote URIs, multiple scenes, invalid extensions and files written by other tools.
- [ ] Test on Windows and Linux.

### 4. Code health

- [ ] `MPEG_media.from_dict` calls an undefined `MPEG` class. The importer reads the JSON directly and doesn't use it. Either use the classes in `com/` for import as well, or remove what is unused.
- [ ] Move the state of `MediaLibrary` and `VideoTextures` from class level to the export instance.
- [ ] Check buffer index rewriting with meshopt compression, which writes two buffers. It is expected to break.
- [ ] Add `.gitattributes` (the repository mixes CRLF and LF), a linter and the missing `__init__.py` files.

### 5. Distribution

- [ ] Confirm whether the 5G-MAG license allows publishing on extensions.blender.org, which requires GPL-compatible licenses. It probably doesn't.
- [ ] Otherwise, host an extension repository (`blender --command extension server-generate`), for example on GitHub Pages, so users get updates in Blender. Build the package on each tag.

### 6. Usability

- [ ] Add actions to set up a video texture or an audio source in one step.
- [ ] Show warnings in the object panel, for example when a sound is stereo.
