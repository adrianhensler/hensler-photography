#!/bin/bash
# Tests scripts/backup.sh, restore.sh and setup-backup.sh in a temporary folder,
# with a local restic repository instead of B2 and a stand-in for docker.
# Needs root, restic and sqlite3: sudo bash tests/backup/test.sh
set -uo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
FAILS=0

export BACKUP_CONFIG="$T/config.env" BACKUP_ROOT="$T/backups" BACKUP_STATE_DIR="$T/state"
export BACKUP_VOLUMES_DIR="$T/volumes" BACKUP_LOCK_FILE="$T/lock" BACKUP_ENV_FILE="$T/dotenv"
export BACKUP_CRON_FILE="$T/cron" BACKUP_LOG="$T/backup.log" RESTIC_CACHE_DIR="$T/cache" BACKUP_WEEKLY=1
PROD_DB="$T/volumes/hensler_photography_gallery-db/_data"
PROD_IMG="$T/volumes/hensler_photography_gallery-images/_data"
DEV_DB="$T/volumes/hensler_test_gallery-data/_data"
DEV_IMG="$T/volumes/hensler_test_gallery-images/_data"
mkdir -p "$PROD_DB" "$PROD_IMG" "$DEV_DB" "$DEV_IMG" "$T/bin"

# Stand-ins: docker and crontab record calls; restic can be pointed at a local repo.
printf '#!/bin/bash\necho "$*" >>"%s"\n' "$T/docker.calls" >"$T/bin/docker"
cat >"$T/bin/crontab" <<S
#!/bin/bash
if [ "\$1" = "-l" ]; then cat "$T/crontab"; else cat >"$T/crontab"; fi
S
chmod +x "$T/bin/"*
export PATH="$T/bin:$PATH"

ok() { if eval "$2"; then echo "ok   - $1"; else echo "FAIL - $1"; FAILS=$((FAILS + 1)); fi; }
run() { "$REPO/scripts/$1.sh" "${@:2}" >"$T/out" 2>&1; }
photos() { sqlite3 "$1/gallery.db" 'SELECT count(*) FROM images;'; }

sqlite3 "$PROD_DB/gallery.db" "CREATE TABLE images(id INTEGER PRIMARY KEY, filename TEXT, deleted_at TEXT);
  INSERT INTO images(filename, deleted_at) VALUES ('a.jpg',NULL),('b c.jpg',NULL),('gone.jpg','2026-01-01');"
echo photo-a >"$PROD_IMG/a.jpg"; echo photo-b >"$PROD_IMG/b c.jpg"; echo 'KEY=value' >"$T/dotenv"
sqlite3 "$DEV_DB/gallery.db" "CREATE TABLE images(id INTEGER PRIMARY KEY, filename TEXT); INSERT INTO images(filename) VALUES ('dev.jpg');"
echo dev >"$DEV_IMG/dev.jpg"

mkdir -p "$BACKUP_ROOT/20260101_020000"
run backup; code=$?
ok "works before B2 is set up" "[ $code -eq 0 ]"
ok "says off-server is not configured" "grep -q '\"offsite\":\"not configured\"' $T/state/status.json"
ok "leaves old dated backups alone" "[ -d $BACKUP_ROOT/20260101_020000 ]"
ok "backup folder is private" "[ \$(stat -c %a $BACKUP_ROOT) = 700 ]"

echo 'RESTIC_REPOSITORY=' >"$BACKUP_CONFIG"
run backup; code=$?
ok "incomplete settings fail" "[ $code -ne 0 ] && grep -q '\"result\":\"failed\"' $T/state/status.json"

# Setup: a wrapper sends the B2 address it writes to a local repository.
rm "$BACKUP_CONFIG"
REAL_RESTIC=$(command -v restic)
printf '#!/bin/bash\nexport RESTIC_REPOSITORY="%s"\nexec "%s" "$@"\n' "$T/repo" "$REAL_RESTIC" >"$T/bin/restic"
chmod +x "$T/bin/restic"
printf '%s\n' '5 5 * * * /other/job' '0 2 * * 1,4 /opt/prod/hensler_photography/scripts/backup.sh >> x 2>&1' >"$T/crontab"
# shellcheck disable=SC2016
PASS='p$(touch '"$T"'/pwned) "q'"'"' #x'
printf '%s\n' my-bucket s3.us-west-004.backblazeb2.com id key "$PASS" "$PASS" | run setup-backup; code=$?
ok "setup succeeds" "[ $code -eq 0 ]"
[ $code -eq 0 ] || cat "$T/out"
ok "settings file is private" "[ \$(stat -c %a $BACKUP_CONFIG) = 600 ]"
ok "odd password characters are not executed" "[ ! -e $T/pwned ]"
ok ".env becomes private" "[ \$(stat -c %a $T/dotenv) = 600 ]"
ok "old cron line removed, others kept" "[ \"\$(cat $T/crontab)\" = '5 5 * * * /other/job' ]"
ok "nightly schedule installed" "grep -q '^0 2 \* \* \* root' $T/cron"
ok "no secrets in output" "! grep -q touch $T/out"
ok "off-server backup recorded" "grep -q '\"offsite\":\"ok\"' $T/state/status.json"

before=$(sha256sum "$BACKUP_CONFIG")
printf '%s\n' my-bucket s3.us-west-004.backblazeb2.com id key wrong wrong | run setup-backup; code=$?
ok "wrong password is refused and settings kept" "[ $code -ne 0 ] && [ \"\$(sha256sum $BACKUP_CONFIG)\" = \"$before\" ]"

BACKUP_WEEKLY=7 run backup; code=$?
ok "weekly prune and check pass" "[ $code -eq 0 ]"

run restore dev latest; code=$?
ok "restore into dev from restic" "[ $code -eq 0 ] && [ \$(photos $DEV_DB) = 3 ] && cmp -s '$PROD_IMG/b c.jpg' '$DEV_IMG/b c.jpg'"
[ $code -eq 0 ] || cat "$T/out"
ok "restore keeps existing photos" "[ -f $DEV_IMG/dev.jpg ]"
ok "restore saved the old database" "[ \$(sqlite3 $BACKUP_ROOT/pre-restore-dev-*.db 'SELECT count(*) FROM images') = 1 ]"
ok "API stopped, then started" "[ \"\$(tr '\n' ' ' <$T/docker.calls)\" = 'stop hensler_test-api-1 start hensler_test-api-1 ' ]"
ok "download folder removed" "! ls -d $BACKUP_ROOT/restore.* 2>/dev/null"

run restore fetch latest "$T/fetched"; code=$?
ok "fetch downloads settings too" "[ $code -eq 0 ] && cmp -s $T/dotenv $T/fetched/env"

sqlite3 "$PROD_DB/gallery.db" "DELETE FROM images WHERE id=1;"
echo no | run restore prod local; code=$?
ok "production restore needs confirmation" "[ $code -ne 0 ] && [ \$(photos $PROD_DB) = 2 ]"
echo 'restore prod' | run restore prod local; code=$?
ok "production restore from local copy" "[ $code -eq 0 ] && [ \$(photos $PROD_DB) = 3 ]"
run restore dev '../../etc'; code=$?
ok "odd version names are refused" "[ $code -ne 0 ]"

rm "$PROD_IMG/a.jpg"
run backup; code=$?
ok "missing photo is flagged but still saved" "[ $code -ne 0 ] && grep -q a.jpg $T/out && grep -q '\"offsite\":\"ok\"' $T/state/status.json"

snap() { find "$BACKUP_ROOT/current" -type f -exec sha256sum {} + | sort; }
# shellcheck disable=SC2034 # used inside the eval in ok()
good=$(snap)
mv "$PROD_IMG" "$T/img"; mkdir "$PROD_IMG"
run backup; code=$?
ok "empty photo folder fails and keeps the last copy" "[ $code -ne 0 ] && [ \"\$(snap)\" = \"\$good\" ]"
rmdir "$PROD_IMG"; mv "$T/img" "$PROD_IMG"
cp "$PROD_DB/gallery.db" "$T/db"; head -c 8192 /dev/urandom >"$PROD_DB/gallery.db"
run backup; code=$?
ok "corrupt database fails and keeps the last copy" "[ $code -ne 0 ] && [ \"\$(snap)\" = \"\$good\" ]"
cp "$T/db" "$PROD_DB/gallery.db"; echo photo-a >"$PROD_IMG/a.jpg"

(flock 8; run backup) 8>"$T/lock"; code=$?
ok "two runs cannot overlap" "[ $code -ne 0 ] && grep -q 'Another backup' $T/out"

mv "$T/repo" "$T/repo-offline"
run backup; code=$?
ok "upload failure is reported" "[ $code -ne 0 ] && grep -q '\"step\":\"uploading to B2\"' $T/state/status.json"

echo
if [ "$FAILS" -ne 0 ]; then echo "$FAILS failed"; exit 1; fi
echo "All backup tests passed"
