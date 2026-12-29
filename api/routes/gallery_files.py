"""
Photo files at /assets/gallery/.

WebP variants are public and carry no camera metadata. Everything else in
the folder is an original exactly as uploaded, which only its signed-in
owner may download (ADR 0006). In production Caddy serves the variants
itself and sends the rest here; in development all of it comes here.
"""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from api.database import get_db_connection
from api.routes.auth import get_current_user
from api.services.image_deletion import GALLERY_DIR

router = APIRouter(tags=["gallery-files"])


@router.api_route("/assets/gallery/{filename}", methods=["GET", "HEAD"])
async def gallery_file(request: Request, filename: str):
    path = GALLERY_DIR / filename

    if filename.endswith(".webp"):
        if not path.is_file():
            raise HTTPException(404, "File not found")
        return FileResponse(path)

    # Signed-out requests get the same 401 whether or not the file exists
    user = await get_current_user(request)
    async with get_db_connection() as db:
        cursor = await db.execute(
            "SELECT original_filename FROM images "
            "WHERE filename = ? AND user_id = ? AND deleted_at IS NULL",
            (filename, user.id),
        )
        row = await cursor.fetchone()
    if not row or not path.is_file():
        raise HTTPException(404, "File not found")

    return FileResponse(
        path,
        filename=row[0] or filename,  # saved under the photographer's own file name
        headers={"Cache-Control": "private, no-store"},
    )
