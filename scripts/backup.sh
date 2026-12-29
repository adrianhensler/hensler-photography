#!/bin/bash
################################################################################
# Hensler Photography - nightly backup
#
# 1. Copies the database, photos and .env to BACKUP_ROOT/current (one local copy).
# 2. Checks the copy, and only then replaces the previous one.
# 3. Uploads it, encrypted, to Backblaze B2 with restic and expires old versions.
# 4. Writes status.json (no secrets) so monitoring can spot a failed or missed run.
#
# Run scripts/setup-backup.sh once to configure B2 and the schedule. See BACKUP.md.
# Usage: sudo ./scripts/backup.sh
################################################################################
set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/backup-common.sh
. "${SCRIPT_DIR}/backup-common.sh"

DB_SRC="${VOLUMES_DIR}/hensler_photography_gallery-db/_data/gallery.db"
IMAGES_SRC="${VOLUMES_DIR}/hensler_photography_gallery-images/_data"
ENV_SRC="${BACKUP_ENV_FILE:-/opt/prod/hensler_photography/.env}"
INCOMING="${BACKUP_ROOT}/incoming"
PREVIOUS="${BACKUP_ROOT}/previous"

STARTED_AT=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
STEP="starting"
OFFSITE="not reached"

# status.json carries fixed words and timestamps only, so it is safe to read.
write_status() {
    local result="$1" last_ok
    last_ok=$(cat "${STATE_DIR}/last-offsite-success" 2>/dev/null || true)
    printf '{"result":"%s","step":"%s","offsite":"%s","startedAt":"%s","finishedAt":"%s","lastOffsiteSuccess":"%s"}\n' \
        "$result" "$STEP" "$OFFSITE" "$STARTED_AT" "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$last_ok" \
        >"${STATE_DIR}/status.json.tmp"
    chmod 644 "${STATE_DIR}/status.json.tmp"
    mv "${STATE_DIR}/status.json.tmp" "${STATE_DIR}/status.json"
}

on_exit() {
    local code=$?
    if [ "$code" -ne 0 ]; then
        log_error "Backup failed while ${STEP}"
        write_status failed
    fi
}

make_local_copy() {
    STEP="copying the database"
    [ -f "$DB_SRC" ] || die "Database not found at $DB_SRC"
    # A run that died between the two renames below leaves only PREVIOUS.
    if [ ! -d "$CURRENT" ] && [ -d "$PREVIOUS" ]; then mv "$PREVIOUS" "$CURRENT"; fi
    rm -rf "$INCOMING"
    mkdir -p "$INCOMING"
    sqlite3 "$DB_SRC" ".timeout 30000" ".backup '${INCOMING}/gallery.db'"

    STEP="checking the database"
    db_is_sound "${INCOMING}/gallery.db" || die "Database copy failed its integrity check"

    STEP="copying photos"
    [ -d "$IMAGES_SRC" ] || die "Photo folder not found at $IMAGES_SRC"
    cp -a "$IMAGES_SRC" "${INCOMING}/gallery-images"

    STEP="copying settings"
    [ -f "$ENV_SRC" ] || die "Settings file not found at $ENV_SRC"
    install -m 600 "$ENV_SRC" "${INCOMING}/env"
}

check_photos() {
    STEP="checking photos"
    local rows files
    rows=$(sqlite3 "${INCOMING}/gallery.db" "SELECT count(*) FROM images $(active_images_where "${INCOMING}/gallery.db");")
    files=$(find "${INCOMING}/gallery-images" -type f | wc -l)
    if [ "$rows" -gt 0 ] && [ "$files" -eq 0 ]; then
        die "Database lists $rows photos but the photo folder is empty"
    fi
    MISSING=$(missing_photos "${INCOMING}/gallery.db" "${INCOMING}/gallery-images")
    log "Copied $rows photo records and $files files"
}

replace_local_copy() {
    STEP="replacing the local copy"
    rm -rf "$PREVIOUS"
    if [ -d "$CURRENT" ]; then mv "$CURRENT" "$PREVIOUS"; fi
    mv "$INCOMING" "$CURRENT"
    rm -rf "$PREVIOUS"
}

upload() {
    STEP="uploading to B2"
    OFFSITE="failed"
    restic unlock --quiet # removes stale locks only
    restic backup --quiet --host "$RESTIC_HOSTNAME" --tag "$RESTIC_TAG" "$CURRENT"

    # Keep every old version while files are missing: they may be needed.
    if [ -z "$MISSING" ]; then
        STEP="expiring old versions"
        restic forget --quiet --host "$RESTIC_HOSTNAME" --tag "$RESTIC_TAG" \
            --keep-daily 14 --keep-weekly 8 --keep-monthly 12
        if [ "${BACKUP_WEEKLY:-$(date +%u)}" = "7" ]; then
            restic prune --quiet
            STEP="checking stored data"
            restic check --quiet --read-data-subset=10%
        fi
    fi
    OFFSITE="ok"
    date -u '+%Y-%m-%dT%H:%M:%SZ' >"${STATE_DIR}/last-offsite-success"
}

main() {
    require_root
    require_tools sqlite3 flock
    take_lock
    mkdir -p "$BACKUP_ROOT" "$STATE_DIR"
    chmod 700 "$BACKUP_ROOT"
    chmod 755 "$STATE_DIR"
    trap on_exit EXIT

    log "Backup started"
    make_local_copy
    check_photos
    replace_local_copy
    log "Local copy is ready at $CURRENT"

    if load_offsite_config; then
        require_tools restic
        upload
        log "Off-server copy is ready"
    elif [ -f "$CONFIG_FILE" ]; then
        STEP="reading the B2 settings"
        die "$CONFIG_FILE is incomplete. Run scripts/setup-backup.sh again"
    else
        OFFSITE="not configured"
        log "WARNING: no off-server copy. Run scripts/setup-backup.sh to set up B2"
    fi

    if [ -n "$MISSING" ]; then
        STEP="checking photos"
        die "Saved, but these photos have no file: $(tr '\n' ' ' <<<"$MISSING")"
    fi
    STEP="done"
    write_status ok
    log "Backup complete"
}

main "$@"
