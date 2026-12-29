# Operations

Looking after the live sites. All commands run in `/opt/prod/hensler_photography`.

## Deploy

After the pull request is merged and its checks are green:

```bash
git pull origin main
```

Then, depending on what changed:

| Changed | Run |
|---|---|
| `sites/` | nothing, the files are live after the pull |
| `api/` | `docker compose up -d --build api` |
| `Caddyfile` | `docker compose restart web` |
| `docker-compose.yml` | `docker compose up -d` |

`docker compose restart` alone never ships an `api/` change: the code is inside
the image. Then check the sites:

```bash
npm run health
docker compose ps
docker compose logs --tail=50 api web
```

## Roll back

Revert the pull request on GitHub (the **Revert** button opens a new one),
merge it, and deploy as above. Don't check out old commits or reset `main` in
the production folder: it must always match `main` on GitHub.

If the site is down and can't wait for checks, `git checkout <last good commit>`
in the production folder, deploy, and follow up with the revert. Return to
`main` with `git checkout main && git pull` once it is merged.

Code rollbacks don't touch the database or photos. To restore those, see
[BACKUP.md](../../BACKUP.md).

## Accounts

There is no page for these yet.

```bash
docker compose exec api python -m api.cli_utils list-users
docker compose exec api python -m api.cli_utils set-password <username> '<new password>'
```

Passwords need 12 characters with upper and lower case, a digit and a symbol.
Setting one signs that person out everywhere.

## Checks

```bash
df -h /                    # disk space
docker stats --no-stream   # memory and CPU
npm run backup:list        # off-server backup versions
```

## Releases

Move the changelog's Unreleased section under a version number in a pull
request. After it is merged, tag `main` and push the tag; GitHub Actions
publishes the release.

```bash
git tag -a v2.2.0 -m "v2.2.0" && git push origin v2.2.0
```
