# shellcheck shell=bash
# shellcheck disable=SC2034 # the scripts that source this use these
# Shared by backup.sh, restore.sh and setup-backup.sh. Sourced, never run.
# Paths can be overridden from the environment so tests never touch real data.

CONFIG_FILE="${BACKUP_CONFIG:-/etc/hensler-backup.env}"
BACKUP_ROOT="${BACKUP_ROOT:-/opt/backups/hensler_photography}"
STATE_DIR="${BACKUP_STATE_DIR:-/var/lib/hensler-backup}"
VOLUMES_DIR="${BACKUP_VOLUMES_DIR:-/var/lib/docker/volumes}"
LOCK_FILE="${BACKUP_LOCK_FILE:-/run/lock/hensler-backup.lock}"
RESTIC_TAG="hensler-photography"
RESTIC_HOSTNAME="hensler-photography"
CURRENT="${BACKUP_ROOT}/current"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"; }
log_error() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] ERROR: $*" >&2; }
die() { log_error "$*"; exit 1; }

require_root() {
    [ "$EUID" -eq 0 ] || die "Must be run as root (use sudo)"
}

require_tools() {
    local tool
    for tool in "$@"; do
        command -v "$tool" >/dev/null || die "$tool is not installed"
    done
}

# One backup or restore at a time.
take_lock() {
    exec 9>"$LOCK_FILE"
    flock -n 9 || die "Another backup or restore is running"
}

# Loads the off-server credentials. Returns 1 if setup has not been run.
load_offsite_config() {
    [ -f "$CONFIG_FILE" ] || return 1
    set -a
    # shellcheck disable=SC1090
    . "$CONFIG_FILE"
    set +a
    export RESTIC_CACHE_DIR="${RESTIC_CACHE_DIR:-/var/cache/hensler-backup}"
    [ -n "${RESTIC_REPOSITORY:-}" ] && [ -n "${RESTIC_PASSWORD:-}" ]
}

db_is_sound() {
    [ "$(sqlite3 "$1" 'PRAGMA integrity_check;' 2>/dev/null)" = "ok" ]
}

active_images_where() {
    if sqlite3 "$1" "SELECT name FROM pragma_table_info('images');" | grep -qx deleted_at; then
        echo "WHERE deleted_at IS NULL"
    fi
}

# Prints the original filename of every active photo that has no file.
missing_photos() {
    local db="$1" dir="$2" name names
    names=$(sqlite3 "$db" "SELECT filename FROM images $(active_images_where "$db");") || return 1
    while IFS= read -r name; do
        [ -z "$name" ] || [ -s "${dir}/${name}" ] || echo "$name"
    done <<<"$names"
}
