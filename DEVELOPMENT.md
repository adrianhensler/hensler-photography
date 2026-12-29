# Development

How to change the site and test it. Deploying, rolling back and looking after
the server are in [docs/guides/OPERATIONS.md](docs/guides/OPERATIONS.md).

## Two separate copies

| | Development | Production |
|---|---|---|
| Folder | `/opt/dev/hensler_photography` | `/opt/prod/hensler_photography` |
| Compose file | `docker-compose.local.yml`, project `hensler_test` | `docker-compose.yml` |
| Proxy config | `Caddyfile.local` | `Caddyfile` |
| Ports | 8080 | 80 and 443 |
| Database and photos | `hensler_test_*` volumes | `hensler_photography_*` volumes |

Never edit files in the production folder. It only ever receives `git pull`.

## Start the dev stack

```bash
cd /opt/dev/hensler_photography
cp .env.example .env    # first time only, then fill in the values
docker compose -p hensler_test -f docker-compose.local.yml up -d
```

- https://hensler.photography:8080/
- https://adrian.hensler.photography:8080/ and `/manage`
- https://liam.hensler.photography:8080/ and `/manage`

Use these addresses, not `localhost:8080`: the proxy picks the site by host
name and answers only over HTTPS. On a new machine, point the three names at
it in `/etc/hosts`.

The sites and `api/` are mounted into the containers, so edits show up without
a rebuild. Rebuild the API after changing `api/requirements.txt` or
`api/Dockerfile`:

```bash
docker compose -p hensler_test -f docker-compose.local.yml up -d --build api
```

## Make a change

1. `git checkout main && git pull`, then `git checkout -b feature/short-name`.
2. Build it, and look at it in a browser at phone and desktop widths.
3. Run the tests below.
4. Push the branch and open a pull request. Direct pushes to `main` are
   blocked, and the `backend` and `test` checks must pass.
5. After the merge, deploy with the steps in OPERATIONS.md.

Coding rules, vocabulary and the performance and accessibility targets are in
[CLAUDE.md](CLAUDE.md). Changes to the management console follow the
[design spec](https://hensler.photography/design.html).

## Tests

**Backend** (about a minute):

```bash
docker compose -p hensler_test exec api python -m pytest api/tests/ -q -o asyncio_mode=auto
```

See [api/tests/README.md](api/tests/README.md).

**Browser** (Playwright, against the running dev stack, in Chromium, Firefox
and WebKit):

```bash
npm install && npx playwright install --with-deps   # first time only
npm test
npx playwright test tests/url-filters.spec.js       # one file
npm run test:ui                                     # interactive
npx playwright show-report                          # last report
```

CI starts with an empty database, so browser tests that need photos are
skipped there. Run them locally before merging a gallery change.

**By hand**, for anything visitors see: the slideshow (auto and manual), the
lightbox with a keyboard, the category links and the back button, and the
browser console for errors.
