#!/bin/bash
################################################################################
# Hensler Photography - restore the database and photos
#
# Usage:
#   sudo ./scripts/restore.sh list                    List off-server versions
#   sudo ./scripts/restore.sh dev  local|latest|<id>  Restore into the dev stack
#   sudo ./scripts/restore.sh prod local|latest|<id>  Restore into production
#   sudo ./scripts/restore.sh fetch latest|<id> DIR   Download only, change nothing
#
# "local" is the copy on this server; "latest" and <id> come from Backblaze B2.
# The database being replaced is saved first. Photos are added, never deleted.
# .env is not restored automatically: use fetch, then copy it by hand.
################################################################################
set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/backup-common.sh
. "${SCRIPT_DIR}/backup-common.sh"

WORK=""
API_CONTAINER=""

usage() { sed -n '5,14p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 2; }

cleanup() {
    local code=$?
    if [ -n "$API_CONTAINER" ]; then
        log "Starting $API_CONTAINER"
        docker start "$API_CONTAINER" >/dev/null || { log_error "Could not start $API_CONTAINER"; code=1; }
    fi
    if [ -n "$WORK" ]; then rm -rf "$WORK"; fi
    exit "$code"
}

need_offsite() {
    require_tools restic
    load_offsite_config || die "Off-server backups are not set up. Run scripts/setup-backup.sh"
}

fetch_version() {
    [[ "$1" =~ ^(latest|[0-9a-f]{8,64})$ ]] || die "Version must be 'latest' or an ID from the list"
    need_offsite
    log "Downloading $1 from B2"
    restic restore "$1:${CURRENT}" --quiet --host "$RESTIC_HOSTNAME" --tag "$RESTIC_TAG" --target "$2"
}

check_source() {
    db_is_sound "$1/gallery.db" || die "The backup's database failed its integrity check. Nothing was changed"
    [ -d "$1/gallery-images" ] || die "The backup has no photo folder. Nothing was changed"
    local missing
    missing=$(missing_photos "$1/gallery.db" "$1/gallery-images")
    if [ -n "$missing" ]; then log "WARNING: photos without a file: $(tr '\n' ' ' <<<"$missing")"; fi
}

confirm() {
    [ "$1" = "prod" ] || return 0
    local answer
    echo "This replaces the LIVE database. Photos and edits newer than the backup will disappear from the site."
    read -r -p "Type 'restore prod' to continue: " answer
    [ "$answer" = "restore prod" ] || die "Cancelled. Nothing was changed"
}

apply() {
    local source="$1" target="$2" db_dir images_dir container saved
    case "$target" in
        prod) container=hensler_photography-api-1
              db_dir="${VOLUMES_DIR}/hensler_photography_gallery-db/_data"
              images_dir="${VOLUMES_DIR}/hensler_photography_gallery-images/_data" ;;
        dev)  container=hensler_test-api-1
              db_dir="${VOLUMES_DIR}/hensler_test_gallery-data/_data"
              images_dir="${VOLUMES_DIR}/hensler_test_gallery-images/_data" ;;
    esac
    if [ ! -d "$db_dir" ] || [ ! -d "$images_dir" ]; then
        die "The $target volumes don't exist. Start that stack once first"
    fi

    # Copy photos first: they only add files, so a failure here changes nothing visible.
    cp -a "${source}/gallery-images/." "${images_dir}/"
    install -m 644 "${source}/gallery.db" "${db_dir}/gallery.db.restoring"

    log "Stopping $container"
    API_CONTAINER="$container"
    docker stop "$container" >/dev/null

    if [ -f "${db_dir}/gallery.db" ]; then
        saved="${BACKUP_ROOT}/pre-restore-${target}-$(date '+%Y%m%d_%H%M%S').db"
        # .backup also folds in any unfinished journal left by the API.
        sqlite3 "${db_dir}/gallery.db" ".backup '${saved}'" ||
            cp -a "${db_dir}/gallery.db" "$saved"
        log "Previous database saved to $saved"
    fi
    rm -f "${db_dir}/gallery.db-journal" "${db_dir}/gallery.db-wal" "${db_dir}/gallery.db-shm"
    mv "${db_dir}/gallery.db.restoring" "${db_dir}/gallery.db"
    db_is_sound "${db_dir}/gallery.db" || die "The restored database failed its check. The old one is in $BACKUP_ROOT"
    log "Restored $(sqlite3 "${db_dir}/gallery.db" 'SELECT count(*) FROM images;') photo records into $target"
}

main() {
    local command="${1:-}"
    case "$command" in
        list) [ $# -eq 1 ] || usage ;;
        dev | prod) [ $# -eq 2 ] || usage ;;
        fetch) [ $# -eq 3 ] || usage ;;
        *) usage ;;
    esac
    require_root
    require_tools sqlite3 flock

    if [ "$command" = "list" ]; then
        need_offsite
        restic snapshots --host "$RESTIC_HOSTNAME" --tag "$RESTIC_TAG"
        return
    fi

    take_lock
    if [ "$command" = "fetch" ]; then
        [ ! -e "$3" ] || die "$3 already exists. Choose a new folder"
        mkdir -p "$3"
        fetch_version "$2" "$3"
        check_source "$3"
        log "Downloaded to $3. It contains secrets (env): delete it when finished"
        return
    fi

    require_tools docker
    mkdir -p "$BACKUP_ROOT"
    trap cleanup EXIT
    local source="$CURRENT"
    if [ "$2" != "local" ]; then
        WORK=$(mktemp -d "${BACKUP_ROOT}/restore.XXXXXX")
        source="$WORK"
        fetch_version "$2" "$source"
    fi
    [ -f "${source}/gallery.db" ] || die "No backup found at $source"
    check_source "$source"
    confirm "$command"
    apply "$source" "$command"
}

main "$@"
