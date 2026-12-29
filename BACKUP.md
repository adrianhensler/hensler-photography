# Backup and Restore Guide

## Overview

A nightly job (02:00 server time) makes one checked local copy, then uploads it encrypted to Backblaze B2 with [restic](https://restic.net). There is no downtime.

| Copy | Where | History |
|------|-------|---------|
| Local | `/opt/backups/hensler_photography/current` | Latest only |
| Off-server | Private Backblaze B2 bucket, encrypted | 14 daily, 8 weekly, 12 monthly |
| Whole server | Hostinger weekly VPS snapshot | Managed by Hostinger |

**Included:** the SQLite database, all photos (originals and WebP variants), and `.env`.
**Not included:** code and site files (GitHub) and TLS certificates (Caddy requests new ones).

The website has no access to B2. The key is in `/etc/hensler-backup.env`, readable only by root.

> **Keep the encryption password and B2 key in a password manager.** If the server is lost, they are needed to restore. Nobody can recover a lost encryption password.

## Setup (once)

1. In Backblaze, create a **private** B2 bucket. Set its lifecycle to keep prior versions for 30 days.
2. Create an application key limited to that bucket, with **Read and Write** access.
3. Generate a long encryption password and save it in your password manager.
4. On the server:

```bash
sudo /opt/prod/hensler_photography/scripts/setup-backup.sh
```

It installs restic, asks for the details (secrets stay hidden), runs a first backup, and replaces the old cron entry with `/etc/cron.d/hensler-photography-backup`. Run it again to change the key.

Until setup is run, `backup.sh` makes the local copy only and logs a warning.

5. Test a restore into the dev stack (see below).
6. After that succeeds, the old dated copies in `/opt/backups/hensler_photography/` can be deleted. The scripts never delete them.

## Checking backups

```bash
cat /var/lib/hensler-backup/status.json                    # last result, no secrets
tail -50 /var/log/hensler-backup.log                       # log
sudo ./scripts/restore.sh list                             # off-server versions
sudo ./scripts/backup.sh                                   # run one now
```

Each run fails, and keeps the previous local copy, if the database is damaged or the photo folder is missing or empty. If individual photos have no file, the backup is saved but reported as failed, and no old versions are expired. On Sundays it also removes unused data and re-reads 10% of what is stored in B2.

`status.json` holds `result` and `lastOffsiteSuccess`. A monitor should alert if `result` is not `ok`, or if `lastOffsiteSuccess` is empty or more than about 26 hours old.

## Restoring

```bash
sudo ./scripts/restore.sh dev latest      # newest off-server version, into dev
sudo ./scripts/restore.sh prod local      # the copy on this server, into production
sudo ./scripts/restore.sh prod <id>       # a specific version from "list"
```

The script checks the backup, stops the API, saves the current database as `/opt/backups/hensler_photography/pre-restore-*.db`, swaps in the backup, and starts the API again. Production asks for confirmation first. Photos are added, never deleted. Pre-restore copies are kept until you delete them.

Restoring into dev replaces the dev database, including its accounts, with production's.

To get single files or `.env`:

```bash
sudo ./scripts/restore.sh fetch latest /root/hensler-restore
```

`.env` is saved there as `env`. Delete the folder when finished, because it contains secrets.

## Rebuilding a lost server

Restore the Hostinger snapshot if there is one, then restore the newest version from B2. Otherwise:

1. Install Docker and clone the repository to `/opt/prod/hensler_photography`.
2. Run `sudo apt install restic sqlite3`.
3. Download the backup **before running setup**, so a backup of the empty server is not uploaded:

```bash
export RESTIC_REPOSITORY=s3:https://<endpoint>/<bucket>/hensler-photography
read -rs RESTIC_PASSWORD; export RESTIC_PASSWORD
read -r AWS_ACCESS_KEY_ID; export AWS_ACCESS_KEY_ID
read -rs AWS_SECRET_ACCESS_KEY; export AWS_SECRET_ACCESS_KEY
restic restore latest:/opt/backups/hensler_photography/current --target /opt/backups/hensler_photography/current
```

Run this in a root shell (`sudo -i`).

4. Copy `/opt/backups/hensler_photography/current/env` to `/opt/prod/hensler_photography/.env`.
5. Create the networks that `docker-compose.yml` marks as external, then run `docker compose up -d`.
6. Run `sudo ./scripts/restore.sh prod local`, then check the sites.
7. Run `sudo ./scripts/setup-backup.sh` to resume nightly backups.

## Tests

`sudo bash tests/backup/test.sh` needs restic and sqlite3. It uses temporary folders and never touches real data. CI runs it on every pull request.

**Maximum data loss:** about 24 hours.
