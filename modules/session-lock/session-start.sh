# shellcheck shell=bash
# Starts the Hyprland session of tty1 without an interactive shell. The drop-in
# of getty@tty1 runs it inside a PAM login session of the deployment user.
#
# usage: session-start TOOL_DIRECTORY PASSWD
#
# An exit starts the unit again after 2 s, without an end: SSH stays usable, and
# a tty1 that stops trying would need root to repair.
set -u
bin=$1
passwd=$2
locker=/etc/nix-config/session-lock
skip=$HOME/.local/state/nix-config/session-lock-skip
# While this file exists, the units of desktop.sessionLock.waitingUnits wait.
locked=$XDG_RUNTIME_DIR/nix-config-session-locked

# First of all: a skip file that is written in a running session must stay for
# the next real start.
"$bin/systemctl" --user --quiet is-active graphical-session.target && exit 0

"$bin/rm" -f -- "$locked"

# No keyboard signal can end or stop the start, and Ctrl+S cannot hang its output.
"$bin/stty" -isig -ixon

# A file that cannot be deleted opens nothing: it would open each later session.
skipped=false
if "$bin/rm" -- "$skip" 2>/dev/null; then
  skipped=true
fi

# Only a positive answer opens the session. Each error locks it.
read -r _ state _ < <("$passwd" --status)
passwordless=false
if [[ $state == NP || $state == L ]]; then
  passwordless=true
  echo "session-start: the account has no password, so the session starts unlocked" >&2
fi

# A login shell loads the environment of the account. It gets a command, so it
# never shows a prompt. Each word is plain text for every shell.
session="exec $bin/uwsm start -- hyprland.desktop"

if [[ $passwordless == false ]]; then
  if [[ $skipped == true ]]; then
    echo "session-start: the skip file starts this session unlocked" >&2
    "$bin/systemd-run" --user --quiet --on-active=30s --timer-property=AccuracySec=1s "$bin/notify-send" \
      -u critical "Session lock skipped" \
      "The skip file started this session unlocked. The next session is locked."
  else
    # Without the second `--`, start-hyprland drops the arguments and the
    # session starts unlocked.
    session+=" -- --locked-cmd $locker"
    : >"$locked"
  fi

  exec "$SHELL" -lc "$session"
fi

# An account without a password has no other local login. It gets a shell when the
# compositor cannot start, and none after a session that ran. systemd forgets the
# ended unit, so the target is watched while the session starts.
started=$(
  {
    until "$bin/systemctl" --user --quiet is-active graphical-session.target; do
      "$bin/sleep" 0.5
    done
    echo yes
  } &
  watcher=$!
  "$SHELL" -lc "$session" >&2
  kill "$watcher" 2>/dev/null
)
[[ $started == yes ]] && exit 0

"$bin/stty" sane
exec "$SHELL" -l
