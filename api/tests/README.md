# Backend tests

CI runs these on every PR (the `backend` job in `.github/workflows/test.yml`),
inside the production image.

To run them yourself, use the dev API container (the host has no Python deps):

```bash
cd /opt/dev/hensler_photography
docker compose -p hensler_test exec api python -m pytest api/tests/ -q -o asyncio_mode=auto
```

The `-o asyncio_mode=auto` flag is required in the container: only `api/` is
mounted, so the repo-root `pytest.ini` (which sets the same option) is not
visible there. Without it, DB-backed tests error with
`'async_generator' object has no attribute ...`.

The tests use a throwaway temp-file database, never the dev one. `conftest.py`
sets `DATABASE_PATH` *before* importing any `api.*` module (the path is frozen
at import time) and builds the schema from the real `SCHEMA` +
`run_migrations()`, so it cannot drift from production.

**Adding a route that takes a photo id?** Add it to the list in
`test_gallery_security.py`, which checks that a photographer can't reach
anyone else's photos.
