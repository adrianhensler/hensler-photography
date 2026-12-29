# Hensler Photography

Three websites and the system that runs them:

- **[hensler.photography](https://hensler.photography)**: the front door
- **[adrian.hensler.photography](https://adrian.hensler.photography)**: Adrian's portfolio
- **[liam.hensler.photography](https://liam.hensler.photography)**: Liam's portfolio

The site is openly built with AI. It is meant to show what AI can do, and to be
a good home for the photographers' work
([why both](docs/decisions/0004-goals-ai-showcase-and-photography.md)).

## What it does

**For visitors**: a slideshow, a gallery that keeps every photo's proportions,
a full-screen viewer, and a page for each photo.

**For photographers**, after signing in at `/manage`:
- Upload photos. AI drafts the title, caption, tags and alt text, and drafts
  stay marked until a person edits or approves them.
- Publish, feature, edit and delete photos, and download the originals.
- See which photos visitors look at, without cookies or personal details.

Originals are stored untouched and only their owner can download them. Visitors
get WebP copies without camera or location data in the file.

## How it is built

One Caddy container serves the three sites and gets their certificates. One
FastAPI container handles the console, the API and photo processing, with a
SQLite database. The public pages are plain HTML, CSS and JavaScript with no
build step. Photo descriptions come from the Claude API.

```
api/        FastAPI app, console templates, backend tests
sites/      main/, adrian/, liam/ and the shared gallery code
tests/      browser tests (Playwright)
scripts/    backup and restore
docs/       to-do list, decisions, guides, reviews
```

## Run it

You need Docker, and `ANTHROPIC_API_KEY` for the AI drafts.

```bash
cp .env.example .env    # then fill in the values
docker compose -p hensler_test -f docker-compose.local.yml up -d
```

[DEVELOPMENT.md](DEVELOPMENT.md) covers the addresses to open and the tests.

## Documentation

| | |
|---|---|
| [DEVELOPMENT.md](DEVELOPMENT.md) | Changing and testing the site |
| [docs/guides/OPERATIONS.md](docs/guides/OPERATIONS.md) | Deploying, rolling back, accounts |
| [BACKUP.md](BACKUP.md) | Backups and restores |
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the parts fit together |
| [DATABASE.md](DATABASE.md) | Tables and useful queries |
| [docs/TODO.md](docs/TODO.md) | Open work |
| [docs/ROADMAP_PUBLIC.md](docs/ROADMAP_PUBLIC.md) | Where the project is going |
| [docs/decisions/](docs/decisions/README.md) | Why things are the way they are |
| [CHANGELOG.md](CHANGELOG.md) | What changed |
| [CLAUDE.md](CLAUDE.md) | Working rules for AI agents |

## License

Copyright © 2025 Adrian Hensler. All rights reserved. The code is public for
transparency and collaboration. Commercial use, redistribution or derivative
works need explicit permission.
