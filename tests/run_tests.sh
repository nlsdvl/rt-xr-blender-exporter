#!/bin/sh
# Runs the add-on tests in Blender (background mode): the export/import round-trip, then story authoring.
#
# usage: tests/run_tests.sh [path/to/blender] [work dir]
#
# BLENDER_USER_SCRIPTS points Blender at this repository's `addons` directory,
# so the add-on is loaded from the working copy.
#
# The story test also packages the story when STORY_PACKAGE_PYTHON names a Python with gltf-mpeg-media
# (and GPAC_PATH, if set, selects the GPAC build); see tests/test_story.py.

set -e
REPO="$(cd "$(dirname "$0")/.." && pwd)"
BLENDER="${1:-${BLENDER:-blender}}"
WORK_DIR="${2:-$(mktemp -d)}"

for TEST in test_roundtrip test_story; do
    BLENDER_USER_SCRIPTS="$REPO" "$BLENDER" -b --factory-startup --python-exit-code 1 \
        --python "$REPO/tests/$TEST.py" -- "$WORK_DIR/$TEST"
done
