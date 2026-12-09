#!/usr/bin/env bash
# Usage: remoteapp-ime.sh <probe> compose|absent|restart|unwatched
set -euo pipefail

if [[ ${1:-} != --session ]]; then
  scratch=$(mktemp -d)
  trap 'rm -rf "$scratch"' EXIT
  export XDG_CONFIG_HOME="$scratch/config" XDG_DATA_HOME="$scratch/data"
  export XDG_CACHE_HOME="$scratch/cache" XDG_STATE_HOME="$scratch/state"
  export XDG_RUNTIME_DIR="$scratch/run" XMODIFIERS=@im=fcitx
  export XDG_SESSION_TYPE=x11 LC_ALL=C.UTF-8 ASAN_OPTIONS=detect_leaks=0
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
    dbus-run-session --config-file="$scratch/dbus.conf" -- bash "$0" --session "$1" "$2" "$scratch"
  exit
fi

probe=$2
scenario=$3
scratch=$4
case $scenario in
  compose | absent) limit=20 ;;
  restart | unwatched) limit=40 ;;
  *)
    echo "Unknown scenario: $scenario" >&2
    exit 2
    ;;
esac

start_fcitx() {
  fcitx5 -D --disable=wayland,waylandim,ibusfrontend,portal >>"$scratch/fcitx.log" 2>&1 &
  fcitx_pid=$!
  for ((attempt = 0; attempt < 100; attempt++)); do
    if fcitx5-remote --check >/dev/null 2>&1; then
      break
    fi
    sleep 0.1
  done
  if ! fcitx5-remote --check >/dev/null || ! "$probe" --im-owner present; then
    cat "$scratch/fcitx.log"
    return 1
  fi
}

stop_fcitx() {
  kill "$fcitx_pid"
  wait "$fcitx_pid" || true
  unset fcitx_pid
  "$probe" --im-owner absent
}

# Wait for a probe line that matches the pattern, or fail after the given number of tenth
# seconds. The lines only synchronize; the probe's exit status decides the scenario.
wait_for_line() {
  for ((attempt = 0; attempt < $2; attempt++)); do
    if grep -qxE "$1" "$scratch/probe.log"; then
      return 0
    fi
    kill -0 "$probe_pid" || return 1
    sleep 0.1
  done
  grep -qxE "$1" "$scratch/probe.log"
}

# Wait for a context on the restarted input method, then compose and end the probe.
compose_on_new_context() {
  if ! wait_for_line 'XIM context [0-9]+' 100; then
    echo "The probe did not open a context on the new input method." >&2
    xdotool key Escape
    wait "$probe_pid" || true
    exit 1
  fi
  compose_text
  fcitx5-remote -c
  xdotool key Escape
}

# Compose and commit two characters, with one Zhuyin component removed and retyped.
compose_text() {
  fcitx5-remote -s chewing
  fcitx5-remote -o
  xdotool key --delay 180 s u BackSpace u 3 c l 3 Return
}

cleanup() {
  if [[ -v probe_pid ]]; then
    kill "$probe_pid" 2>/dev/null || true
    wait "$probe_pid" 2>/dev/null || true
    cat "$scratch/probe.log"
  fi
  if [[ -v fcitx_pid ]]; then
    kill "$fcitx_pid" 2>/dev/null || true
    wait "$fcitx_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT

start_fcitx
fcitx5-remote -c

timeout "$limit" "$probe" "$scenario" >"$scratch/probe.log" 2>&1 &
probe_pid=$!
wait_for_line 'XIM ready' 100

case $scenario in
  compose)
    xdotool key --delay 120 a BackSpace Delete
    compose_text
    xdotool key --delay 170 BackSpace Delete
    fcitx5-remote -c
    xdotool key --delay 150 BackSpace Delete Escape
    ;;
  absent)
    stop_fcitx
    xdotool key --delay 120 a BackSpace Delete Escape
    ;;
  restart)
    stop_fcitx
    start_fcitx
    compose_on_new_context
    ;;
  unwatched)
    # Restart the input method while the window has no focus and no context.
    window=$(grep -oE '^XIM window 0x[0-9a-f]+$' "$scratch/probe.log")
    "$probe" --focus root
    wait_for_line 'XIM context lost' 100
    stop_fcitx
    start_fcitx
    "$probe" --focus "${window#XIM window }"
    compose_on_new_context
    ;;
esac
status=0
wait "$probe_pid" || status=$?
unset probe_pid
cat "$scratch/probe.log"
exit "$status"
