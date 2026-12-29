# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Quick Reference

**Key Documentation:**
- **DATABASE.md** - Complete database schema, creation instructions, and common queries
- **ARCHITECTURE.md** - System design and technical architecture
- **DEVELOPMENT.md** - Making and testing changes
- **docs/guides/OPERATIONS.md** - Deploying, rolling back, accounts
- **docs/TODO.md** - The only list of open work

## Public Repository Notice

**This code is publicly visible on GitHub**: https://github.com/adrianhensler/hensler-photography

### Guidelines for Public Code
- **Security first**: Never commit secrets, API keys, or credentials
- **XSS prevention**: Always escape user input before DOM insertion (use `escapeHtml()`)
- **Test before push**: Run `npm test` and manual verification on dev server (port 8080)

## AI Coding Working Agreement

### Non-Negotiables
1. **Make it work first.** Only refactor after tests pass and behavior is correct.
2. **Small, reviewable diffs.** Prefer multiple small commits over one big change.
3. **Do not change tests** unless explicitly instructed (or adding coverage for new behavior).
4. **No new dependencies** without approval. If needed, explain why and list alternatives.
5. **Ask before destructive actions** (deletes, migrations, data resets, force pushes, wide refactors).

### Workflow: Plan → Build → Verify → Summarize

**Plan** (before edits):
- Restate goal in 1-2 lines
- List files to touch
- Define acceptance criteria (what proves this is done)

**Build** (implementation):
- Follow existing patterns unless told otherwise
- Prefer straightforward code over clever code
- Keep functions small; isolate side effects at edges

**Verify** (always run):
- Run targeted tests for changed areas, then full suite
- Check lint/format, typecheck if present
- Test on port 8080 before production

**Summarize** (after completion):
- What changed and why (bullet list)
- How verified (commands run + results)
- Any follow-ups or known limitations

### Backend Quality Attributes
- **Idempotency**: Re-running same operation should not duplicate/corrupt state
- **Reproducibility**: Pin dependencies, avoid time-dependent behavior in core logic
- **Traceability**: Log inputs, key decisions, outputs; include run_id for async operations
- **Auditability**: Prefer append-only history for important records

### Change Management (Light)
- **Division of labor**: Adrian provides taste, priorities, and final calls. Agents propose, implement to best practices, and **flag drift** (stale docs, red CI, guardrail conflicts) instead of silently working around it.
- Every behavior change lands via PR. CI must be green: GitHub requires the `backend` and `test` checks before merging.
- Decisions that won't be obvious from the diff in six months get a short record in `docs/decisions/` (see its README for format and when to write one).
- Design/brand guardrails live in `docs/reviews/photography-site-2026-03-02/final_synthesis_sonnet46.md`. Deviating from them requires Adrian's explicit sign-off, recorded in a decision record.
- **Management console spec: `sites/main/design.html`** (public at hensler.photography/design.html; ADR 0003). Read it before any `/manage` UI change and follow it. A change that departs from it updates the page in the same PR, including a dated line in its change log. Never let the console drift from the spec silently.
- Use the **Domain Vocabulary** (below) in code, commits, docs, and discussion so it is always unambiguous which surface or user is meant.

## Code Quality Standards

### JavaScript Style
- **Pure vanilla JS**: No frameworks (React, Vue, etc.) for frontend
- **ES6+ syntax**: Use arrow functions, destructuring, template literals
- **No jQuery**: Use native DOM APIs
- **Function size**: Keep functions under 50 lines; extract if larger
- **Single responsibility**: Each function does one thing well
- **DRY principle**: Extract duplicate code into reusable functions

### Security Checklist
- ✅ Escape all user input with `escapeHtml()` before inserting into DOM
- ✅ Use event listeners (addEventListener) instead of inline onclick handlers
- ✅ Validate URL parameters against known database values
- ✅ Never use `eval()` or `innerHTML` with unescaped user data
- ✅ Review all string interpolation in template literals for XSS risks

### Performance Targets
- **Gallery load time**: < 1 second on 4G connection
- **First Contentful Paint**: < 1.5 seconds
- **Lazy loading**: Images load progressively as user scrolls
- **WebP optimization**: Use responsive srcset with 400px/800px/1200px variants

### Accessibility
- **Alt text**: All images must have descriptive alt attributes
- **Keyboard navigation**: Lightbox navigable via keyboard
- **Reduced motion**: Respect `prefers-reduced-motion` setting
- **Semantic HTML**: Use proper heading hierarchy (h1, h2, h3)

## Project Overview

Multi-site photography portfolio using a **single Caddy container** serving three domains:
- `hensler.photography` → sites/main/ (the hub — brand front door linking to both portfolios)
- `liam.hensler.photography` → sites/liam/ (Liam's portfolio site)
- `adrian.hensler.photography` → sites/adrian/ (Adrian's portfolio site)

## Project Direction

**Two co-equal goals** (ADR 0004). Neither is traded away for the other; a change that serves one while undermining the other needs Adrian's sign-off and a decision record.

1. **AI showcase.** The site is openly an AI-built project and demonstrates what AI can do: the code, the workflow, and the metadata pipeline.
2. **Photographers' showcase.** A public, marketable home for the photographers' work (Adrian, Liam, and anyone hosted later), eventually selling prints.

**Principles that reconcile them:**
- **AI is honest, never hidden.** Visitors can tell AI-drafted text from human-reviewed text. The site never pretends there is no AI.
- **The photograph is the loudest thing.** AI provenance is quiet (a small note, not a badge), and console chrome stays calm: no robot badges and no cost talk in UI copy.
- **Humans review AI output.** AI-drafted metadata stays marked (the sand dot in the console, a quiet note for visitors) until a person edits it or explicitly approves it. Publishing does not count as approval.
- **Decisions are recorded.** Work done from the "AI tools" frame and from the "photography" frame must not quietly contradict each other: goal-affecting changes get an ADR; console changes update design.html's change log.

Sequence for the photography goal (each stage must earn the next; details and tax notes in `docs/roadmap-sales.md`):
1. **Visitor-first galleries** — polished public UX; no admin/CMS concepts leaking into visitor-facing surfaces
2. **Per-image permalink pages** (`/photo/{slug}`) + **inquiry-based print sales** — validate demand at near-zero build cost
3. **Storefront** under the Hensler Photography umbrella — only after inquiries prove demand

## Domain Vocabulary

Canonical names — use these instead of ad-hoc alternatives:

**People**
- **Visitor** — anyone browsing the public sites. (Not "public user" or "consumer".)
- **Photographer** — authenticated user who uploads and curates; matches the `photographer` DB role. (Not "uploading user".)
- **Admin** — role with account/system management rights.

**Sites**
- **Hub** — `hensler.photography` (sites/main), the brand front door.
- **Portfolio site** — `adrian.` / `liam.` subdomains.

**Surfaces**
- **Public gallery** — the visitor-facing gallery on a portfolio site, composed of the **hero slideshow**, **selection**, **gallery grid**, and **lightbox**. (Not "landing gallery".)
- **Management console** — everything under `/manage` (auth required).
- **Gallery manager** — `/manage/gallery`, where photographers curate metadata, publish state, and featured flags. (Not "upload gallery" — upload is its own page, `/manage/upload`.)

**Content states**
- **Published** — visible to visitors. **Draft** — not visible to visitors (`published = 0`), whether never published or taken down. **Unpublish** is the action that returns a published image to draft. (Not "unpublished" as a state name.)
- **Featured** — a curation flag set in the gallery manager. Fills the hero slideshow (3 or more) and the **selection** (12 or more).
- **Selection** — the featured photos as the public gallery's opening view, large and one at a time (ADR 0007). Visitors see the word "selected", never "featured".

## Backend API System

Python/FastAPI backend for image management on the same port as the static sites (routes in `api/main.py` and `api/routes/`; stack and dependencies in `api/requirements.txt`; database schema in DATABASE.md).

Console page setup, validation, file storage and commands: `api/CLAUDE.md`. Read it before backend or `/manage` work.

## Frontend: Public Gallery

Structure and gallery.js notes: `sites/CLAUDE.md`. Read it before changing the public gallery.

**When making changes**:
- Preserve aspect ratios in gallery (hard requirement)
- Image URLs come from the API — do not hardcode them
- Keep UI chrome secondary to the photography (brand guardrail); no admin/CMS concepts (featured flags, tag pills) in visitor-facing surfaces
- Test slideshow cycling and manual navigation
- Verify responsive breakpoints (mobile, tablet, desktop)
- Check Network tab: WebP variants loading, `/api/track` events firing
- Tags are lightbox metadata only — never public filter controls

## Critical Architecture Decisions

### Single Container, Multiple Domains
All sites run in one Caddy container on ports 80/443. Caddy manages TLS certificates per domain. Keeps deployment simple; no port conflicts when adding new sites.

### Dual Configuration System

**Production**: `Caddyfile` + `docker-compose.yml`
- Three separate domain blocks, auto-HTTPS via Let's Encrypt

**Development**: `Caddyfile.local` + `docker-compose.local.yml`
- The same three host names on port 8080, over HTTPS (`localhost:8080` has no site)

Same sites/ directory structure in both; test locally with identical production behavior.

## Common Commands

### Directory Structure

```
/opt/
├── prod/hensler_photography/    # Production (ports 80/443)
└── dev/hensler_photography/     # Development (port 8080)
```

**Never edit files in `/opt/prod/` directly.** Make changes in `/opt/dev/`, test, commit, deploy via git pull.

### Development (Port 8080)

```bash
cd /opt/dev/hensler_photography

# Start dev stack
docker compose -p hensler_test -f docker-compose.local.yml up -d

# Stop dev stack
docker compose -p hensler_test -f docker-compose.local.yml down

# URLs:
# https://hensler.photography:8080/         (hub)
# https://liam.hensler.photography:8080/    (Liam's site)
# https://adrian.hensler.photography:8080/  (Adrian's site)
# https://adrian.hensler.photography:8080/manage  (management)
```

### Production Deployment

> **Direct pushes to main are blocked.** All changes require a Pull Request with passing CI.

```bash
# 1. Work in dev, test on port 8080
cd /opt/dev/hensler_photography

# 2. Create feature branch
git checkout -b feature/my-improvement
git add <files>
git commit -m "Description"
git push origin feature/my-improvement

# 3. Create PR
gh pr create --title "..." --body "..."

# 4. After PR merged, deploy
cd /opt/prod/hensler_photography
git pull origin main
# api/ changes require an image rebuild (restart alone ships nothing):
docker compose up -d --build api
# Caddyfile changes: docker compose restart web
# docker-compose.yml changes: docker compose up -d
# sites/ static changes: no container action needed (bind-mounted)

# 5. Verify health
curl -I https://hensler.photography/healthz
curl -I https://liam.hensler.photography/healthz
curl -I https://adrian.hensler.photography/healthz
```

### Testing

```bash
# Install deps (first time)
npm install && npx playwright install --with-deps

# Run all tests (requires dev server on port 8080)
npm test

# Interactive UI
npm run test:ui

# Debug specific test
npx playwright test --debug tests/sites.spec.js
```

## Adding a New Site

1. Create `sites/foo/` with `index.html` and `assets/`
2. Add domain block to `Caddyfile` (copy security headers from existing block)
3. Add the same block to `Caddyfile.local` with `:8080` after the host name
4. Test at `https://foo.hensler.photography:8080/` before deploying

## Backup

Nightly at 02:00 via `scripts/backup.sh`: one checked local copy in `/opt/backups/hensler_photography/current`, plus encrypted versions in Backblaze B2 (restic). Restore with `scripts/restore.sh`. See BACKUP.md; ADR 0005.
