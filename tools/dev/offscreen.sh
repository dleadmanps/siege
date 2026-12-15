#!/bin/bash
# Runs a command (normally a Godot render/test run) on its own invisible Hyprland monitor, so test
# windows render on the GPU but never appear on the user's screens or take focus.
#
#   tools/dev/offscreen.sh godot --path . --resolution 1600x900 --script res://tools/dev/groundshot.gd -- ...
#
# Each run gets a fresh headless output and workspace far outside the desktop layout (the cursor can't
# reach it), removed again afterwards. Output and exit code come back as if the command ran directly.
# Nothing is written to the Hyprland config: the output and rules exist only at runtime.
set -u
[ $# -gt 0 ] || { echo "usage: $0 COMMAND [ARGS...]" >&2; exit 2; }

# One GPU job at a time across all agents (shared with tools/dev/gpu_lock.sh), so parallel work
# queues up instead of stacking renders on the GPU.
exec 9>/tmp/claude-1000/siege-gpu.lock
flock 9

res=1920x1080
prev=""
for a in "$@"; do
	[ "$prev" = "--resolution" ] && res=$a
	prev=$a
done

id="offscreen-$$-$RANDOM"
dir=$(mktemp -d)
cleanup() {
	[ -f "$dir/pid" ] && [ ! -f "$dir/done" ] && kill "$(cat "$dir/pid")" 2>/dev/null
	hyprctl output remove "$id" >/dev/null 2>&1
	rm -rf "$dir"
}
trap cleanup EXIT
trap 'exit 143' TERM INT HUP

hyprctl output create headless "$id" >/dev/null
# Hyprland 0.57 takes runtime settings as Lua through hyprctl eval.
hyprctl eval "hl.monitor({output='$id', mode='$res@60', position='$((30000 + RANDOM % 20000))x$((30000 + RANDOM % 20000))', scale=1}); hl.workspace_rule({workspace='name:$id', monitor='$id', default=true})" >/dev/null

{
	printf 'cd %q\n' "$PWD"
	printf '%q ' "$@"
	printf '> %q 2>&1 &\necho $! > %q\nwait $!\necho $? > %q\n' "$dir/log" "$dir/pid" "$dir/done"
} > "$dir/run.sh"

hyprctl eval "hl.dispatch(hl.dsp.exec_cmd('bash $dir/run.sh', {workspace='name:$id silent'}))" >/dev/null
# Wait for the command to finish (or vanish without reporting, e.g. killed from outside).
while [ ! -f "$dir/done" ]; do
	sleep 0.5
	if [ -f "$dir/pid" ] && ! kill -0 "$(cat "$dir/pid")" 2>/dev/null; then
		sleep 0.5
		[ -f "$dir/done" ] || echo 1 > "$dir/done"
	fi
done
cat "$dir/log"
exit "$(cat "$dir/done")"
