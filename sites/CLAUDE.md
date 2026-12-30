# Public gallery (sites/)

## Frontend: Public Gallery Architecture

Both portfolio sites share the same visitor-first page structure:
hero → category row → selection or justified grid → about/contact → footer.

- **Entry points**: `sites/adrian/index.html`, `sites/liam/index.html`
- **Gallery logic**: `sites/shared/gallery.js` (IIFE module)
- **API-driven**: Gallery loads from `/api/gallery/published?user_id=N` on page load
- **Responsive images**: srcset with WebP variants (400px/800px/1200px)
- **Hero**: full-bleed slideshow (~82vh, `object-fit: cover`), ghost-typography title overlaid, deterministic first slide, auto-cycles 5s, pauses on hover, skeleton shimmer while loading
- **Ghost typography**: Playfair Display, 300 weight, lowercase, overlaid on the hero
- **Gallery grid**: justified flexbox rows sized by API `aspect_ratio` (thumbnail/medium srcset); stacks full-width below 640px
- **Selection**: the featured photos, one large photo at a time; the opening view once 12 are featured (ADR 0007), otherwise the grid is
- **Lightbox**: GLightbox (self-hosted at `sites/shared/vendor/glightbox/` — production CSP blocks CDNs) using large (1200px) variants; shows title, caption, EXIF-when-shared, category/tag metadata
- **Analytics**: Tracks impressions, clicks, views, scroll depth, duration
- **No frameworks**: Pure vanilla HTML/CSS/JS, no build process

### Gallery.js Architecture

**File**: `sites/shared/gallery.js` — IIFE module, used by both adrian and liam sites; its section comments map the module structure, and the analytics event names are defined inline.

**Modifying gallery.js**: Changes affect both sites. Use DocumentFragment for batch DOM inserts. All user input (URL params, DB values) must be escaped.

### Gallery Filtering & URL Synchronization

- **Category row is the only public filter**: `?category=wildlife`. Without a param visitors get the selection when there is one, else every photo; `?view=all` always means every photo
- A category earns a public link only with ≥ 3 published images; below 2 qualifying categories the row shows only "selected" and "all", or hides when there is no selection either
- Category state synced to URL; browser history (back/forward) supported
- URL categories are validated against known database values (XSS protection); invalid values fall back to all
- Hero slideshow is independent of the category filter: featured images when ≥ 3 exist, otherwise all published. When the selection shows, it starts on the second featured photo and ends on the first (ADR 0007)
