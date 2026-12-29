#!/bin/sh
# Start as root only long enough to hand the data folders to the app user,
# then drop privileges. Volumes created before this image, and databases put
# back by scripts/restore.sh, are owned by root.
set -e
if [ "$(id -u)" = "0" ]; then
    find /data /app/assets/gallery ! -user app -exec chown app:app {} +
    exec setpriv --reuid=app --regid=app --init-groups --no-new-privs -- "$@"
fi
exec "$@"
