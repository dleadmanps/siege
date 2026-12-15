#!/usr/bin/env bash
# Rebuilds the realistic spruce end to end: Blender model + atlas, texture finishing,
# Godot import, and the LOD scene the terrain instances.
set -euo pipefail
cd "$(dirname "$0")/.."
blender --background --factory-startup --python tools/build_spruce.py 2>&1 | grep -E "LOD[0-9]:|EXPORTED|Error|Traceback" || true
python3 tools/finish_spruce_textures.py
godot --headless --path . --import >/dev/null 2>&1 || true
godot --headless --path . --script res://tools/make_spruce_scene.gd 2>&1 | grep -E "LOD|SAVED|TREE|ERROR: [^P]" || true
