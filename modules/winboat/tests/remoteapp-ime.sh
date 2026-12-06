#!/usr/bin/env bash
set -euo pipefail

if [[ ${1:-} != --session ]]; then
  scratch=$(mktemp -d)
  trap 'rm -rf "$scratch"' EXIT
  export XDG_CONFIG_HOME="$scratch/config" XDG_DATA_HOME="$scratch/data"
  export XDG_CACHE_HOME="$scratch/cache" XDG_STATE_HOME="$scratch/state"
  export XDG_RUNTIME_DIR="$scratch/run" XMODIFIERS=@im=fcitx
  export XDG_SESSION_TYPE=x11 LC_ALL=C.UTF-8
  unset WAYLAND_DISPLAY WAYLAND_SOCKET
  mkdir -m 700 -p "$XDG_RUNTIME_DIR" "$XDG_CONFIG_HOME/fcitx5"
  cat >"$XDG_CONFIG_HOME/fcitx5/profile" <<'PROFILE'
[Groups/0]
Name=Default
Default Layout=us
DefaultIM=chewing
[Groups/0/Items/0]
Name=keyboard-us
[Groups/0/Items/1]
Name=chewing
[GroupOrder]
0=Default
PROFILE
  cat >"$scratch/dbus.conf" <<'DBUS'
<busconfig>
  <type>session</type>
  <listen>unix:tmpdir=/tmp</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*"/>
    <allow receive_sender="*"/>
    <allow own="*"/>
  </policy>
</busconfig>
DBUS
  xvfb-run -a -s '-screen 0 1280x800x24 -nolisten tcp' \
    dbus-run-session --config-file="$scratch/dbus.conf" -- bash "$0" --session "$1" "$scratch"
  exit
fi

probe=$2
scratch=$3
fcitx5 -D --disable=wayland,waylandim,ibusfrontend,portal >"$scratch/fcitx.log" 2>&1 &
fcitx_pid=$!

cleanup() {
  if [[ -v probe_pid ]]; then
    kill "$probe_pid" 2>/dev/null || true
    wait "$probe_pid" 2>/dev/null || true
    cat "$scratch/probe.log"
  fi
  kill "$fcitx_pid" 2>/dev/null || true
  wait "$fcitx_pid" 2>/dev/null || true
}
trap cleanup EXIT

for ((attempt = 0; attempt < 100; attempt++)); do
  if fcitx5-remote --check >/dev/null 2>&1 && xprop -root XIM_SERVERS | grep -q fcitx; then
    break
  fi
  sleep 0.1
done
if ! fcitx5-remote --check >/dev/null || ! xprop -root XIM_SERVERS | grep -q fcitx; then
  cat "$scratch/fcitx.log"
  exit 1
fi
fcitx5-remote -c

timeout 20 "$probe" >"$scratch/probe.log" 2>&1 &
probe_pid=$!
for ((attempt = 0; attempt < 100; attempt++)); do
  if grep -q '^XIM ready$' "$scratch/probe.log"; then
    break
  fi
  kill -0 "$probe_pid"
  sleep 0.1
done
grep -q '^XIM ready$' "$scratch/probe.log"

xdotool key --delay 120 a BackSpace Delete
fcitx5-remote -s chewing
fcitx5-remote -o
# Remove and retype a Zhuyin component before committing the two characters.
xdotool key --delay 180 s u BackSpace u 3 c l 3 Return
xdotool key --delay 170 BackSpace Delete
fcitx5-remote -c
xdotool key --delay 150 BackSpace Delete Escape
wait "$probe_pid"
