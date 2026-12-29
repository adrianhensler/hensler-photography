# To do

The one list of open work. Bugs go in GitHub Issues; selling prints is planned
in [roadmap-sales.md](roadmap-sales.md). Remove items when they ship: the
[changelog](../CHANGELOG.md) keeps the history. Last checked 2026-12-29.

## Now

- [ ] **Uptime monitoring**: an outside service that alerts when a site is down
- [ ] **Disk space**: the server disk is 84% full, past the 70% point set for
      considering object storage. See what is using it, then clean up or move photos
- [ ] **Two-step sign-in** for the console
- [ ] **Review the AI drafts**: most published photos still have unreviewed AI text,
      and none are featured, so the slideshow shows everything

## Next

- [ ] **Link previews**: Liam's page has no `og:image`, Adrian's is a relative
      address (it must be a full one), and neither has `twitter:card`
- [ ] **Search engines**: no `robots.txt` or sitemap for the photo pages
- [ ] **Ask about a print** link on each photo page (stage 2 of the sales roadmap)
- [ ] **Sample photos in CI**: about a third of the browser tests are skipped there
      because the database is empty
- [ ] **Change password page**: the API supports it, but the console has no form
- [ ] **New accounts**: creating one doesn't set the photographer's subdomain
- [ ] **Record photo changes** in the audit log. The functions exist in
      `api/audit.py` but nothing calls them
- [ ] **Split the largest files**: the console's `gallery.html`, `upload.html` and
      `analytics.html` (1,500 to 1,900 lines each), then `ingestion.py`,
      `analytics.py` and `gallery.js` (1,000 to 1,300)
- [ ] **Pydantic validators** in `api/models.py` use a deprecated style

## Decisions for Adrian

- [ ] **`/admin`**: remove the old dashboard, or fold it into the console?
- [ ] **Inquiry assistant** (draft PR #49): finish or close?
- [ ] **Consent banner**: is one needed for analytics that use no cookies?
- [ ] **Public analytics** on the front page
      ([plan](planning/PUBLIC_ANALYTICS.md)): still wanted? It needs Liam's approval
- [ ] **Deleted photos** stay on disk forever: the 30-day clean-up
      (`python -m api.cleanup`) exists but nothing runs it. Schedule it, or keep them?

## Later, if needed

- [ ] **Account management page**, when there are more than two photographers
- [ ] **Visitor sources** (UTM links, contact clicks), when prints are for sale

## Won't do

- PostgreSQL: no sign of SQLite being a limit
- Video, social feeds, visitor accounts: out of scope
