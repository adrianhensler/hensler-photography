# 0005 — Off-server backups with restic and Backblaze B2

- **Date:** 2026-12-29
- **Status:** accepted
- **PR:** #103

## Context
Backups ran twice a week and kept two copies on the same disk as the live site. Hostinger's weekly snapshot was the only other protection, and it depends on the same account. In March 2026 restic was replaced with a plain copy script because a local-only restic repository added complexity without adding safety.

## Decision
Back up nightly. Keep one local copy and send encrypted versions to Backblaze B2 with restic (14 daily, 8 weekly, 12 monthly). This brings restic back as a server dependency, because it now provides encryption, history and incremental upload to a separate provider.

## Consequences
- Losing the server or the Hostinger account no longer loses the photos. Data loss is limited to about a day.
- The encryption password and B2 key must also be kept outside the server.
- Root on this server can delete off-server versions, because expiring old ones needs that permission. The bucket's 30-day lifecycle helps with accidents, but not with a determined attacker. Revisit Object Lock if sales begin.
