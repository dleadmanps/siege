#!/bin/bash
# Runs a GPU-heavy command that has no window (Blender Cycles renders and bakes, fps runs that
# already go through offscreen.sh don't need it) while holding the shared GPU lock, so only one GPU
# job runs at a time across all agents.   tools/dev/gpu_lock.sh blender --background ...
exec flock /tmp/claude-1000/siege-gpu.lock "$@"
