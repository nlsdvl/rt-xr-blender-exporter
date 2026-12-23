#!/bin/sh
# Runs the export/import round-trip test in Blender (background mode).
#
# usage: tests/run_tests.sh [path/to/blender] [work dir]
#
# BLENDER_USER_SCRIPTS points Blender at this repository's `addons` directory,
# so the add-on is loaded from the working copy.

set -e
REPO="$(cd "$(dirname "$0")/.." && pwd)"
BLENDER="${1:-${BLENDER:-blender}}"
WORK_DIR="${2:-$(mktemp -d)}"

BLENDER_USER_SCRIPTS="$REPO" "$BLENDER" -b --factory-startup --python-exit-code 1 \
    --python "$REPO/tests/test_roundtrip.py" -- "$WORK_DIR"
