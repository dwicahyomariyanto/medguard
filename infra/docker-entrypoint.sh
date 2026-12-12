#!/bin/sh
# Starts the app as the unprivileged user `medguard` (uid 10001).
# On platforms that mount a fresh, root-owned volume (Fly.io), the image runs this as
# root: it gives the data directory to `medguard` and then drops privileges for good.
set -eu
if [ "$(id -u)" = "0" ]; then
  if [ -n "${MEDGUARD_DATA_DIR:-}" ]; then
    mkdir -p "$MEDGUARD_DATA_DIR"
    chown -R 10001:10001 "$MEDGUARD_DATA_DIR"
    chmod 700 "$MEDGUARD_DATA_DIR"
  fi
  exec setpriv --reuid=10001 --regid=10001 --clear-groups --inh-caps=-all --bounding-set=-all --no-new-privs "$@"
fi
exec "$@"
