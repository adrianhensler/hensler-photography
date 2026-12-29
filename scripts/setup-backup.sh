#!/bin/bash
################################################################################
# Hensler Photography - one-time setup for off-server backups
#
# Installs restic, asks for the Backblaze B2 details, runs a first backup, then
# schedules it nightly. Safe to run again to change the key.
# Usage: sudo ./scripts/setup-backup.sh
################################################################################
set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/backup-common.sh
. "${SCRIPT_DIR}/backup-common.sh"

PROD_DIR="/opt/prod/hensler_photography"
CRON_FILE="${BACKUP_CRON_FILE:-/etc/cron.d/hensler-photography-backup}"
BACKUP_LOG="${BACKUP_LOG:-/var/log/hensler-backup.log}"
ENV_FILE="${BACKUP_ENV_FILE:-${PROD_DIR}/.env}"

ask_secret() {
    local value
    read -r -s -p "$1: " value
    echo >&2
    [ -n "$value" ] || die "Nothing entered"
    printf '%s' "$value"
}

ask_details() {
    read -r -p "Bucket name: " bucket
    [[ "$bucket" =~ ^[A-Za-z0-9-]{6,63}$ ]] || die "That doesn't look like a bucket name"
    read -r -p "Endpoint (like s3.us-west-004.backblazeb2.com): " endpoint
    endpoint="${endpoint#https://}"
    [[ "$endpoint" =~ ^s3\.[a-z0-9-]+\.backblazeb2\.com$ ]] || die "That doesn't look like a B2 endpoint"
    key_id=$(ask_secret "keyID (hidden)")
    app_key=$(ask_secret "applicationKey (hidden)")
    password=$(ask_secret "Backup encryption password (hidden)")
    [ "$password" = "$(ask_secret "Encryption password again")" ] || die "The passwords don't match"
}

# %q quotes each value so the file can be sourced whatever it contains.
write_config() {
    {
        printf 'RESTIC_REPOSITORY=%q\n' "s3:https://${endpoint}/${bucket}/hensler-photography"
        printf 'AWS_ACCESS_KEY_ID=%q\n' "$key_id"
        printf 'AWS_SECRET_ACCESS_KEY=%q\n' "$app_key"
        printf 'RESTIC_PASSWORD=%q\n' "$password"
    } >"$1"
}

connect() {
    load_offsite_config || die "Could not read the new settings"
    if restic cat config >/dev/null 2>&1; then
        log "Connected to the existing backup repository"
    else
        log "Creating the backup repository"
        restic init || die "Could not reach B2 or unlock the repository. Your old settings are unchanged"
    fi
}

# Moves the schedule from root's personal crontab to its own file.
install_schedule() {
    local old saved
    old=$(crontab -l 2>/dev/null || true)
    if grep -q '^[^#].*hensler_photography.*scripts/backup\.sh' <<<"$old"; then
        saved="${STATE_DIR}/crontab.before.$(date '+%Y%m%d_%H%M%S')"
        printf '%s\n' "$old" >"$saved"
        sed '/^[^#].*hensler_photography.*scripts\/backup\.sh/d' <<<"$old" | crontab -
        log "Removed the old schedule. The previous crontab is saved at $saved"
    fi
    cat >"$CRON_FILE" <<CRON
# Installed by scripts/setup-backup.sh. Nightly at 02:00.
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
0 2 * * * root ${PROD_DIR}/scripts/backup.sh >> ${BACKUP_LOG} 2>&1
CRON
    chmod 644 "$CRON_FILE"
    touch "$BACKUP_LOG"
    chmod 644 "$BACKUP_LOG"
}

main() {
    require_root
    if ! command -v restic >/dev/null || ! command -v sqlite3 >/dev/null; then
        log "Installing restic and sqlite3"
        apt-get update -qq
        apt-get install -y -qq restic sqlite3
    fi

    local bucket endpoint key_id app_key password pending
    ask_details
    pending=$(mktemp "${CONFIG_FILE}.XXXXXX")
    # shellcheck disable=SC2064
    trap "rm -f '$pending'" EXIT
    write_config "$pending"
    # Connect with the new details before replacing any that already work.
    local final="$CONFIG_FILE"
    CONFIG_FILE="$pending"
    connect
    mv "$pending" "$final"

    # Only the owner needs these. Compose reads .env as the owner.
    if [ -f "$ENV_FILE" ]; then chmod 600 "$ENV_FILE"; fi

    log "Running the first backup"
    "${SCRIPT_DIR}/backup.sh"
    install_schedule
    log "Done. Backups run nightly at 02:00 and log to $BACKUP_LOG"
    log "Next, test a restore: sudo ${SCRIPT_DIR}/restore.sh dev latest"
}

main "$@"
