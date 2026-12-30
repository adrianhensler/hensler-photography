# 0007 — The photographer's selection opens the gallery

- **Date:** 2026-12-29
- **Status:** accepted
- **PR:** #108

## Context
Visitors met every published photo at once, in upload order. Adrian's original plan was for them to see his own choice of excellent photos first, each with reviewed text, a page of its own and a way to ask about a print. He also asked for a second gallery style. ADR 0002 had limited Featured to the opening slideshow.

## Decision
Once 12 published photos are featured, they become the opening view: large, one at a time, with the title beneath. The grid of every photo is one click away ("all", or `?view=all`). Below 12, visitors get the full grid as before.

This replaces ADR 0002's "Featured becomes hero curation only". The rest of ADR 0002 stands: visitors see "selected", never "featured", and there are no other filters.

## Consequences
- Choosing the opening photos takes a star in the gallery manager, not a deploy.
- The photographer sets the order in the gallery manager (Status: "Featured, in order"; added 2026-12-30). It applies to the selection and the opening slideshow. With a selection, the slideshow starts on the second photo and shows the first one last, so visitors don't meet the same photo twice in a row. The grid stays newest upload first. Newly featured photos go last, so they never replace the opening photo by accident.
- The two styles each have a purpose, so there is no separate layout switch.
- Links to a category still open the grid. A link to a photo outside the selection opens it over the full grid.
- Unreviewed AI titles are marked under the photo, as on the photo page.
- Both portfolio sites follow the same rule. Liam's shows his full grid until he features 12.
- Photo pages carry "Ask about a print" only for photographers who take inquiries (`PRINT_CONTACTS` in `api/routes/photo_page.py`).
