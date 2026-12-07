#!/usr/bin/env bash
# Usage: wait-for-tray.sh BUSCTL SLEEP SECONDS
# Wait up to SECONDS for the StatusNotifierWatcher, so a tray client registers
# its icon. Exit 0 either way: the client can run without a tray.
busctl=$1
sleep=$2
deadline=$((SECONDS + $3))
while ((SECONDS < deadline)); do
  "$busctl" --user --timeout=1s get-property org.kde.StatusNotifierWatcher \
    /StatusNotifierWatcher org.kde.StatusNotifierWatcher RegisteredStatusNotifierItems \
    >/dev/null 2>&1 && exit 0
  "$sleep" 0.1
done
exit 0
