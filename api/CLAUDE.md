# Backend and management console (api/)

### Management Interface Architecture

All `/manage/*` pages use shared template inheritance.

**Navigation Order**: Dashboard → Gallery → Upload → Analytics

**Adding New Management Pages**:
1. Create template extending `photographer/base.html`
2. Add route to `api/main.py` (pass `request` in context for nav detection)
3. Add nav link to `api/templates/photographer/_header.html`

### API Endpoints and Validation

Endpoints are defined in `api/routes/` (read them there; this file listing them has gone stale twice). Metadata formats on save are enforced by the Pydantic validators in `api/models.py` — camera-reported values are ground truth, so validators must accept everything real cameras emit (see PRs #71/#72). Note the asymmetry: ingest stores EXIF unvalidated, saves re-validate.

### File Storage

Variant naming and sizes live in `api/services/image_processor.py`; files are stored in the API container at `/app/assets/gallery/` and served via `/assets/gallery/<filename>`: WebP variants to everyone, originals only to their signed-in owner. Never modify a stored original (ADR 0006).

**Public Gallery Loading**:
- Frontend fetches `/api/gallery/published?user_id=1` on page load
- Browser uses responsive srcset: thumbnails for grid, large for lightbox
- Native lazy loading; 10-20x faster than loading originals

### Backend Commands

```bash
# Initialize database
cd /opt/dev/hensler_photography
docker compose -p hensler_test exec api python -m api.database

# Check API logs
docker compose -p hensler_test logs api --tail 50

# Restart API only
docker compose -p hensler_test restart api

# Query database
docker compose -p hensler_test exec api python -c "
from api.database import get_db
conn = get_db().__enter__()
for row in conn.execute('SELECT id, title, published FROM images WHERE user_id = 1').fetchall():
    print(dict(row))
"
```
