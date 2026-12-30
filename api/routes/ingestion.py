"""
Image ingestion routes with AI-powered metadata generation

Enhanced with structured error handling for AI and human users.
"""

from fastapi import APIRouter, Request, UploadFile, File, Form, HTTPException, Depends
from fastapi.responses import JSONResponse
import traceback
from datetime import datetime
from pathlib import Path
import hashlib
import io
import secrets
import sqlite3

from api.csrf import verify_csrf_token
from api.rate_limit import limiter, RATE_LIMITS
from api.errors import (
    file_too_large_error,
    invalid_file_type_error,
    database_error,
    not_found_error,
)
from api.logging_config import get_logger
from api.models import FeaturedOrder, ImageMetadataUpdate
from api.routes.auth import get_current_user, User
from api.services.photo_address import AddressTaken, address_info, approve_address

# Initialize logger
logger = get_logger(__name__)

router = APIRouter(prefix="/api/images", tags=["images"])


async def verify_image_ownership(image_id: int, current_user: User) -> None:
    """
    Verify that the authenticated user owns the image, or is an admin.
    Returns 404 (not 403) to avoid leaking existence of other users' images.
    """
    from api.database import get_db_connection

    async with get_db_connection() as db:
        cursor = await db.execute(
            "SELECT user_id FROM images WHERE id = ? AND deleted_at IS NULL", (image_id,)
        )
        row = await cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="Image not found")

        if current_user.role != "admin" and row[0] != current_user.id:
            raise HTTPException(status_code=404, detail="Image not found")


# Content fields whose provenance is tracked: ai_generated_<field> is 1 while
# the text is an unreviewed AI draft, 0 once a human edits or approves it.
AI_TRACKED_FIELDS = {
    "title": "ai_generated_title",
    "caption": "ai_generated_caption",
    "description": "ai_generated_description",
    "alt_text": "ai_generated_alt_text",
    "tags": "ai_generated_tags",
    "category": "ai_generated_category",
}


# Fields a person can read and edit in the console. A bare approval covers only
# these: approving text nobody was shown (e.g. the long description) would
# make the provenance record inaccurate.
REVIEWABLE_FIELDS = ["title", "caption", "alt_text", "tags", "category"]


def _normalized(value, field: str = "") -> str:
    """Comparison form for detecting a real edit.

    Ignores surrounding whitespace, and for tags the separator spacing:
    ingest stores "a,b" while the save validator rewrites it as "a, b",
    which must not count as a human edit.
    """
    text = "" if value is None else str(value).strip()
    if field == "tags":
        return ",".join(tag.strip() for tag in text.split(",") if tag.strip())
    return text


# ROUTE ORDER MATTERS: Specific literal paths MUST come before generic path parameters
# Otherwise FastAPI will match /{image_id} before /ingest


@router.post("/ingest")
@limiter.limit(RATE_LIMITS["upload"])
async def ingest_image(
    request: Request,
    file: UploadFile = File(...),
    target_user_id: int = Form(None),
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """
    Upload and process an image with AI analysis

    Steps:
    1. Validate and save original file
    2. Extract EXIF metadata
    3. Analyze with Claude Vision for captions/tags
    4. Generate WebP variants
    5. Insert into database
    6. Return metadata for preview

    Returns structured response with success status, data, and any warnings.
    """
    # Admin may upload on behalf of another user via target_user_id.
    # Non-admins always use their own ID regardless of what was submitted.
    if target_user_id is not None and current_user.role == "admin":
        user_id = target_user_id
    else:
        user_id = current_user.id

    context = {
        "original_filename": file.filename,
        "user_id": user_id,
        "content_type": file.content_type,
    }

    logger.info(f"Starting image ingestion: {file.filename}", extra={"context": context})

    # Validate file type
    allowed_types = ["image/jpeg", "image/jpg", "image/png"]
    if file.content_type not in allowed_types:
        logger.warning(f"Invalid file type: {file.content_type}", extra={"context": context})
        error = invalid_file_type_error(
            filename=file.filename,
            file_type=file.content_type,
            allowed_types=allowed_types,
            context=context,
        )
        return JSONResponse(status_code=error.http_status, content=error.to_dict())

    # Validate file size (20MB max)
    contents = await file.read()
    max_size = 20 * 1024 * 1024
    if len(contents) > max_size:
        logger.warning(
            f"File too large: {len(contents)} bytes",
            extra={"context": {**context, "file_size": len(contents), "max_size": max_size}},
        )
        error = file_too_large_error(
            file_size=len(contents), max_size=max_size, filename=file.filename, context=context
        )
        return JSONResponse(status_code=error.http_status, content=error.to_dict())

    file_path = None
    warnings = []  # Collect non-fatal warnings

    try:
        # Detect actual image format (don't trust browser's content-type),
        # before anything is written to disk. Only the accepted decoders run;
        # anything else fails to open and is rejected, so unknown formats
        # never reach EXIF or variant generation.
        from PIL import Image
        from api.services.image_processor import ACCEPTED_FORMATS

        # Map PIL format to MIME type and saved extension. MPO is a camera
        # multi-picture JPEG.
        format_to_mime = {"jpeg": "image/jpeg", "mpo": "image/jpeg", "png": "image/png"}
        format_to_ext = {"jpeg": ".jpg", "mpo": ".jpg", "png": ".png"}
        try:
            with Image.open(io.BytesIO(contents), formats=ACCEPTED_FORMATS) as img:
                actual_format = img.format.lower()
            actual_media_type = format_to_mime.get(actual_format)
        except Exception as e:
            actual_format, actual_media_type = None, None
            logger.warning(f"Could not detect image format: {e}", extra={"context": context})

        context["actual_format"] = actual_format
        context["actual_media_type"] = actual_media_type

        # Enforce allowlist against the actual detected format, not the
        # browser-supplied Content-Type header (which is client-controlled).
        if actual_media_type not in allowed_types:
            logger.warning(
                f"Actual format {actual_format!r} not in allowlist",
                extra={"context": context},
            )
            error = invalid_file_type_error(
                filename=file.filename,
                file_type=actual_format or "unrecognized",
                allowed_types=allowed_types,
                context=context,
            )
            return JSONResponse(status_code=error.http_status, content=error.to_dict())

        # Generate unique filename. A random component (not just
        # timestamp+content-hash) guarantees two concurrent uploads never
        # share a path on disk, even when the same file is uploaded twice
        # in the same second -- two DB rows sharing a file would mean
        # deleting either one later deletes the other's image too.
        # The extension comes from the detected format, never the uploaded
        # filename: originals are served from /assets/gallery/, and Caddy
        # picks the Content-Type from the extension (an image named .html
        # would be served as a page on the portfolio origin).
        file_hash = hashlib.sha256(contents).hexdigest()[:16]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        unique_id = secrets.token_hex(4)
        ext = format_to_ext[actual_format]
        original_filename = f"{timestamp}_{file_hash}_{unique_id}{ext}"

        context["generated_filename"] = original_filename

        # Save original file
        upload_dir = Path("/app/assets/gallery")
        upload_dir.mkdir(parents=True, exist_ok=True)
        file_path = upload_dir / original_filename

        logger.info(f"Saving file to {file_path}", extra={"context": context})

        with open(file_path, "wb") as f:
            f.write(contents)

        # Import services dynamically
        from api.services.exif import extract_exif
        from api.services.claude_vision import analyze_image
        from api.services.image_processor import generate_variants
        from api.database import get_db_connection
        from slugify import slugify

        # Step 1: Get user's AI style preference
        async with get_db_connection() as db:
            cursor = await db.execute("SELECT ai_style FROM users WHERE id = ?", (user_id,))
            row = await cursor.fetchone()
            ai_style = row[0] if row and row[0] else "balanced"

        context["ai_style"] = ai_style
        logger.info(f"Using AI style: {ai_style}", extra={"context": context})

        # Step 2: Extract EXIF data (never fails, always returns something)
        logger.info("Extracting EXIF metadata", extra={"context": context})
        exif_data = extract_exif(str(file_path))

        # Step 3: Analyze image with Claude Vision (may fail gracefully)
        logger.info("Analyzing image with Claude Vision", extra={"context": context})
        ai_metadata, ai_error = await analyze_image(
            str(file_path),
            user_id=user_id,
            filename=original_filename,
            media_type=actual_media_type,  # Use detected format, not browser's claim
            style=ai_style,  # Use user's preferred AI analysis style
        )

        if ai_error:
            # AI analysis failed, but we continue with fallback
            warnings.append(ai_error.to_dict()["error"])
            logger.warning(
                f"AI analysis failed: {ai_error.message}",
                extra={"context": context, "error_code": ai_error.code.value},
            )

        # Step 3: Generate WebP variants (may fail, but we continue)
        logger.info("Generating WebP variants", extra={"context": context})
        variants, variant_error = generate_variants(
            str(file_path), original_filename, context={**context, "user_id": user_id}
        )

        if variant_error:
            # Variant generation failed - this is more serious but still salvageable
            warnings.append(variant_error.to_dict()["error"])
            logger.error(
                f"Variant generation failed: {variant_error.message}",
                extra={"context": context, "error_code": variant_error.code.value},
            )
            # Continue without variants

        # Step 4: Insert into database
        logger.info("Inserting into database", extra={"context": context})

        # Generate slug from title or filename
        slug_base = slugify(ai_metadata.get("title", Path(file.filename).stem))

        # AI-generated flags: 1 if AI succeeded, 0 if fallback was used
        ai_generated = 1 if ai_error is None else 0

        # Concurrent uploads in the same batch (up to 3 at once) can compute
        # the same slug before either has committed, tripping the
        # UNIQUE(user_id, slug) constraint. Retry with a fresh slug on
        # conflict instead of failing the whole upload.
        max_slug_attempts = 3

        try:
            async with get_db_connection() as db:
                for attempt in range(max_slug_attempts):
                    # Check if slug exists, make it unique
                    cursor = await db.execute(
                        "SELECT COUNT(*) FROM images WHERE user_id = ? AND slug LIKE ?",
                        (user_id, f"{slug_base}%"),
                    )
                    count = (await cursor.fetchone())[0]
                    slug = (
                        f"{slug_base}-{count + 1 + attempt}"
                        if (count > 0 or attempt > 0)
                        else slug_base
                    )

                    try:
                        cursor = await db.execute(
                            """
                                INSERT INTO images (
                                    user_id, filename, slug, original_filename,
                                    title, caption, description, alt_text, tags, category,
                                    camera_make, camera_model, lens,
                                    focal_length, aperture, shutter_speed, iso,
                                    date_taken, location,
                                    width, height, aspect_ratio, file_size,
                                    published, featured, available_for_sale,
                                    ai_generated_title, ai_generated_caption,
                                    ai_generated_description,
                                    ai_generated_alt_text, ai_generated_tags,
                                    ai_generated_category
                                ) VALUES (
                                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                                    ?, ?, ?, ?, ?, ?
                                )
                            """,
                            (
                                user_id,
                                original_filename,
                                slug,
                                file.filename,
                                ai_metadata.get("title", ""),
                                ai_metadata.get("caption", ""),
                                ai_metadata.get("description", ""),
                                # Never the caption: alt text describes the frame for
                                # screen readers, and a copy of the caption is read
                                # twice. Empty falls back to the title on the page.
                                ai_metadata.get("alt_text") or "",
                                (
                                    ",".join(ai_metadata.get("tags", []))
                                    if isinstance(ai_metadata.get("tags"), list)
                                    else ai_metadata.get("tags", "")
                                ),
                                ai_metadata.get("category", ""),
                                exif_data.get("camera_make", ""),
                                exif_data.get("camera_model", ""),
                                exif_data.get("lens", ""),
                                exif_data.get("focal_length", ""),
                                exif_data.get("aperture", ""),
                                exif_data.get("shutter_speed", ""),
                                exif_data.get("iso"),
                                exif_data.get("date_taken", ""),
                                exif_data.get("location", ""),
                                exif_data.get("width"),
                                exif_data.get("height"),
                                exif_data.get("aspect_ratio"),
                                len(contents),
                                0,  # Not published by default
                                0,  # Not featured
                                0,  # Not for sale yet
                                ai_generated,  # ai_generated_title
                                ai_generated,  # ai_generated_caption
                                ai_generated,  # ai_generated_description
                                ai_generated,  # ai_generated_alt_text
                                ai_generated,  # ai_generated_tags
                                ai_generated,  # ai_generated_category
                            ),
                        )
                    except sqlite3.IntegrityError:
                        if attempt == max_slug_attempts - 1:
                            raise
                        logger.warning(
                            f"Slug '{slug}' collided with a concurrent upload, retrying",
                            extra={"context": context},
                        )
                        continue

                    image_id = cursor.lastrowid
                    break

                # Insert variant records
                for variant in variants:
                    await db.execute(
                        """
                            INSERT INTO image_variants (
                                image_id, format, size, filename, width, height, file_size
                            ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            image_id,
                            variant["format"],
                            variant["size"],
                            variant["filename"],
                            variant["width"],
                            variant["height"],
                            variant["file_size"],
                        ),
                    )

                await db.commit()

                logger.info(
                    f"Successfully ingested image ID {image_id}",
                    extra={"context": {**context, "image_id": image_id, "slug": slug}},
                )

        except Exception as db_error:
            logger.error(
                f"Database insertion failed: {db_error}",
                exc_info=db_error,
                extra={"context": context, "error_code": "DATABASE_CONNECTION_FAILED"},
            )

            # Clean up file on database failure
            if file_path and file_path.exists():
                file_path.unlink()

            error = database_error(
                operation="image_insertion",
                error_message=str(db_error),
                context=context,
                stack_trace=traceback.format_exc(),
            )
            return JSONResponse(status_code=error.http_status, content=error.to_dict())

        # Format EXIF for display - include all fields for UI
        exif_display = {
            # Combined legacy fields for backward compatibility
            "camera": (
                f"{exif_data.get('camera_make', '')} " f"{exif_data.get('camera_model', '')}"
            ).strip()
            or None,
            "lens": exif_data.get("lens") or None,
            "focal_length": exif_data.get("focal_length") or None,
            "aperture": exif_data.get("aperture") or None,
            "shutter_speed": exif_data.get("shutter_speed") or None,
            "iso": exif_data.get("iso") or None,
            "date_taken": exif_data.get("date_taken") or None,
            "location": exif_data.get("location") or None,
            "aspect_ratio": exif_data.get("aspect_ratio") or None,
        }

        # Build successful response with warnings
        response_data = {
            "success": True,
            "image_id": image_id,
            "slug": slug,
            "filename": original_filename,
            "title": ai_metadata.get("title", ""),
            "caption": ai_metadata.get("caption", ""),
            "description": ai_metadata.get("description", ""),
            "alt_text": ai_metadata.get("alt_text") or "",
            "tags": ai_metadata.get("tags", ""),
            "category": ai_metadata.get("category", ""),
            # Every text field starts as an unreviewed AI draft when analysis succeeded
            "ai_disclosure": {field: bool(ai_generated) for field in AI_TRACKED_FIELDS},
            "width": exif_data.get("width"),
            "height": exif_data.get("height"),
            "exif": exif_display,
            "variants_generated": len(variants),
        }

        # Include warnings if any occurred
        if warnings:
            response_data["warnings"] = warnings
            logger.info(
                f"Image ingested with {len(warnings)} warning(s)",
                extra={"context": {**context, "warning_count": len(warnings)}},
            )

        return JSONResponse(response_data)

    except Exception as e:
        # Unexpected error during file save or processing
        logger.error(
            f"Unexpected error during ingestion: {e}",
            exc_info=e,
            extra={"context": context, "error_code": "INTERNAL_ERROR"},
        )

        # Clean up file if processing failed
        if file_path and file_path.exists():
            file_path.unlink()

        from api.errors import internal_error

        error = internal_error(
            error_message=str(e), context=context, stack_trace=traceback.format_exc()
        )
        return JSONResponse(status_code=error.http_status, content=error.to_dict())


@router.get("/list")
async def list_images(
    user_id: int = None,
    published: bool = None,
    featured: bool = None,
    category: str = None,
    search: str = None,
    limit: int = 100,
    offset: int = 0,
    with_analytics: bool = False,
    current_user: User = Depends(get_current_user),
):
    """
    List all images with optional filters

    Query parameters:
    - user_id: Filter by photographer (admins only; photographers always see their own)
    - published: Filter by published status (true/false)
    - featured: Filter by featured status (true/false)
    - category: Filter by category
    - search: Search in title, caption, description, tags
    - limit: Max results to return (default 100)
    - offset: Pagination offset (default 0)
    - with_analytics: Include engagement analytics for each image (default false)
    """
    # Photographers can only list their own images; admins may filter by any user_id
    if current_user.role != "admin":
        user_id = current_user.id

    from api.database import get_db_connection

    async with get_db_connection() as db:
        # Build query dynamically
        query = """
            SELECT id, user_id, filename, slug, title, caption, tags, category,
                   published, featured, share_exif, width, height, created_at, updated_at,
                   -- Visitor-visible text still an unreviewed AI draft (NULL = legacy AI)
                   (COALESCE(ai_generated_title, 1) + COALESCE(ai_generated_caption, 1)
                    + COALESCE(ai_generated_alt_text, 1) + COALESCE(ai_generated_tags, 1)
                    + COALESCE(ai_generated_category, 1)) > 0 AS needs_review,
                   sort_order
            FROM images
            WHERE deleted_at IS NULL
        """
        params = []

        if user_id is not None:
            query += " AND user_id = ?"
            params.append(user_id)

        if published is not None:
            query += " AND published = ?"
            params.append(1 if published else 0)

        if featured is not None:
            query += " AND featured = ?"
            params.append(1 if featured else 0)

        if category:
            query += " AND category = ?"
            params.append(category)

        if search:
            query += " AND (title LIKE ? OR caption LIKE ? OR description LIKE ? OR tags LIKE ?)"
            search_term = f"%{search}%"
            params.extend([search_term, search_term, search_term, search_term])

        query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        cursor = await db.execute(query, tuple(params))
        rows = await cursor.fetchall()

        # Get total count
        count_query = """
            SELECT COUNT(*) FROM images WHERE deleted_at IS NULL
        """
        count_params = params[:-2]  # Remove limit and offset

        if user_id is not None:
            count_query += " AND user_id = ?"
        if published is not None:
            count_query += " AND published = ?"
        if featured is not None:
            count_query += " AND featured = ?"
        if category:
            count_query += " AND category = ?"
        if search:
            count_query += (
                " AND (title LIKE ? OR caption LIKE ? OR description LIKE ? OR tags LIKE ?)"
            )

        cursor = await db.execute(count_query, tuple(count_params))
        total = (await cursor.fetchone())[0]

        # Bulk-fetch variant filenames so `image_url` can fall back through
        # progressively lower-quality *generated* variants (full -> large ->
        # medium -> thumbnail) without ever serving the raw upload, which
        # still carries whatever EXIF/GPS the camera embedded regardless of
        # the photographer's share_exif setting.
        image_ids = [row[0] for row in rows]
        variants_by_image: dict[int, dict[str, str]] = {}
        if image_ids:
            placeholders = ",".join("?" * len(image_ids))
            variant_cursor = await db.execute(
                "SELECT image_id, size, filename FROM image_variants "
                f"WHERE image_id IN ({placeholders})",
                tuple(image_ids),
            )
            for variant_row in await variant_cursor.fetchall():
                variants_by_image.setdefault(variant_row[0], {})[variant_row[1]] = variant_row[2]

        images = []
        for row in rows:
            variants = variants_by_image.get(row[0], {})
            thumbnail_filename = variants.get("thumbnail") or f"{Path(row[2]).stem}_thumbnail.webp"
            large_filename = variants.get("large") or f"{Path(row[2]).stem}_large.webp"
            full_filename = (
                variants.get("full")
                or variants.get("large")
                or variants.get("medium")
                or variants.get("thumbnail")
                or thumbnail_filename
            )

            image = {
                "id": row[0],
                "user_id": row[1],
                "filename": row[2],
                "slug": row[3],
                "title": row[4],
                "caption": row[5],
                "tags": row[6],
                "category": row[7],
                "published": bool(row[8]),
                "featured": bool(row[9]),
                "share_exif": bool(row[10]),
                "width": row[11],
                "height": row[12],
                "created_at": row[13],
                "updated_at": row[14],
                "needs_review": bool(row[15]),
                "featured_position": row[16] or 0,
                "thumbnail_url": f"/assets/gallery/{thumbnail_filename}",
                "large_url": f"/assets/gallery/{large_filename}",
                "image_url": f"/assets/gallery/{full_filename}",
            }

            # Include analytics if requested
            if with_analytics:
                analytics_cursor = await db.execute(
                    """
                    SELECT
                        COUNT(CASE WHEN event_type = 'image_impression' THEN 1 END) as impressions,
                        COUNT(CASE WHEN event_type = 'gallery_click' THEN 1 END) as clicks,
                        COUNT(CASE WHEN event_type = 'lightbox_open' THEN 1 END) as lightbox_opens
                    FROM image_events
                    WHERE image_id = ?
                """,
                    (row[0],),
                )

                analytics_row = await analytics_cursor.fetchone()
                impressions = analytics_row[0] or 0
                clicks = analytics_row[1] or 0
                click_rate = (clicks / impressions) if impressions > 0 else 0

                # Calculate engagement level (compared to user's average)
                # This will be calculated later with full portfolio context
                engagement_level = "medium"  # Default

                lightbox_opens = analytics_row[2] or 0

                image["analytics"] = {
                    "impressions": impressions,
                    "clicks": clicks,
                    "lightbox_opens": lightbox_opens,
                    "views": lightbox_opens,
                    "click_rate": round(click_rate, 3),
                    "engagement_level": engagement_level,
                }

            images.append(image)

        # Calculate engagement levels if analytics requested
        if with_analytics and images:
            # Calculate average views across all images
            total_impressions = sum(img["analytics"]["impressions"] for img in images)
            avg_impressions = total_impressions / len(images) if len(images) > 0 else 0

            # Assign engagement levels
            for img in images:
                impressions = img["analytics"]["impressions"]
                if avg_impressions > 0:
                    if impressions >= avg_impressions * 1.5:
                        img["analytics"]["engagement_level"] = "high"
                    elif impressions >= avg_impressions * 0.75:
                        img["analytics"]["engagement_level"] = "medium"
                    else:
                        img["analytics"]["engagement_level"] = "low"
                else:
                    img["analytics"]["engagement_level"] = "low"

        return {"images": images, "total": total, "limit": limit, "offset": offset}


@router.post("/featured-order")
async def set_featured_order(
    order: FeaturedOrder,
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """
    Set the order visitors see the signed-in photographer's featured photos in.

    Body {"image_ids": [...]}: featured photos, first to last. Photos left out
    lose their place and follow the placed ones, newest upload first.
    """
    ids = order.image_ids
    if len(set(ids)) != len(ids):
        raise HTTPException(400, "A photo is listed twice")

    from api.database import get_db_connection

    async with get_db_connection() as db:
        cursor = await db.execute(
            "SELECT id FROM images WHERE user_id = ? AND featured = 1 AND deleted_at IS NULL",
            (current_user.id,),
        )
        featured = {row[0] for row in await cursor.fetchall()}
        if not set(ids) <= featured:
            raise HTTPException(409, "The featured photos have changed")

        await db.execute(
            "UPDATE images SET sort_order = 0 WHERE user_id = ? AND sort_order != 0",
            (current_user.id,),
        )
        await db.executemany(
            "UPDATE images SET sort_order = ? WHERE id = ?",
            [(position, image_id) for position, image_id in enumerate(ids, start=1)],
        )
        await db.commit()

    logger.info(
        "Featured order saved",
        extra={"context": {"user_id": current_user.id, "image_ids": ids}},
    )
    return {"success": True, "image_ids": ids}


@router.post("/{image_id}/publish")
async def set_visibility(
    image_id: int,
    published: bool = True,
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """
    Set image visibility: published=True (public), published=False (private).
    Public images appear on user.hensler.photography, private remain in management interface only.
    """
    await verify_image_ownership(image_id, current_user)

    from api.database import get_db_connection

    async with get_db_connection() as db:
        await db.execute(
            "UPDATE images SET published = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (1 if published else 0, image_id),
        )
        await db.commit()

    return {"success": True, "image_id": image_id, "published": published}


@router.post("/{image_id}/exif-sharing")
async def set_exif_sharing(
    image_id: int,
    share: bool = True,
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """
    Toggle EXIF data sharing for public gallery.

    When share=False:
    - EXIF data not returned in public API
    - Photographer still sees EXIF in management interface

    Privacy considerations:
    - Location data can be hidden
    - Camera/lens info can be hidden
    - Exposure settings can be hidden
    """
    await verify_image_ownership(image_id, current_user)

    from api.database import get_db_connection

    async with get_db_connection() as db:
        await db.execute(
            "UPDATE images SET share_exif = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (1 if share else 0, image_id),
        )
        await db.commit()

    return {"success": True, "image_id": image_id, "share_exif": share}


@router.post("/{image_id}/approve")
async def approve_ai_metadata(
    image_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """
    Mark AI-drafted fields as human-reviewed without editing them (ADR 0004).

    Optional JSON body {"fields": ["title", "caption", ...]}; with no body
    (or no fields) the REVIEWABLE_FIELDS shown in the console are approved.
    Any tracked field may be named explicitly; unknown names are rejected.
    """
    await verify_image_ownership(image_id, current_user)

    fields = list(REVIEWABLE_FIELDS)
    if await request.body():
        try:
            payload = await request.json()
        except ValueError:
            raise HTTPException(400, "Body must be JSON")
        requested = payload.get("fields") if isinstance(payload, dict) else None
        if requested:
            if not isinstance(requested, list):
                raise HTTPException(400, "fields must be a list")
            unknown = [f for f in requested if f not in AI_TRACKED_FIELDS]
            if unknown:
                raise HTTPException(400, f"Unknown fields: {', '.join(map(str, unknown))}")
            fields = requested

    from api.database import get_db_connection

    assignments = ", ".join(f"{AI_TRACKED_FIELDS[f]} = 0" for f in fields)
    async with get_db_connection() as db:
        await db.execute(
            f"UPDATE images SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (image_id,),
        )
        await db.commit()

    logger.info(
        f"AI metadata approved: {image_id}",
        extra={"context": {"image_id": image_id, "fields": fields, "user_id": current_user.id}},
    )
    return {"success": True, "image_id": image_id, "approved_fields": fields}


@router.post("/{image_id}/featured")
async def toggle_featured(
    image_id: int,
    featured: bool = True,
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """Toggle featured status of an image"""
    await verify_image_ownership(image_id, current_user)

    from api.database import get_db_connection

    async with get_db_connection() as db:
        await db.execute(
            "UPDATE images SET featured = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (1 if featured else 0, image_id),
        )
        await db.commit()

    return {"success": True, "image_id": image_id, "featured": featured}


@router.post("/{image_id}/address")
async def approve_photo_address(
    image_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """
    Approve the photo's public address.

    Optional JSON body {"address": "..."}: the photographer's typed address,
    normalized to URL form; 409 if another photo holds it. With no address,
    it is made from the saved title. Also used to change an approved
    address; the old one keeps working as a redirect. Idempotent.
    """
    await verify_image_ownership(image_id, current_user)

    requested = None
    if await request.body():
        try:
            payload = await request.json()
        except ValueError:
            raise HTTPException(400, "Body must be JSON")
        requested = payload.get("address") if isinstance(payload, dict) else None
        if requested is not None and (not isinstance(requested, str) or len(requested) > 200):
            raise HTTPException(400, "address must be text of at most 200 characters")

    from api.database import get_db_connection

    async with get_db_connection() as db:
        try:
            change = await approve_address(db, image_id, requested)
        except AddressTaken as taken:
            raise HTTPException(409, f"Another photo already uses the address {taken}")
        await db.commit()
        address = await address_info(db, image_id)

    logger.info(
        f"Photo address approved: {image_id}",
        extra={"context": {"image_id": image_id, **change, "user_id": current_user.id}},
    )
    return {"success": True, "image_id": image_id, "address": address}


# Generic path parameter routes come AFTER specific literal paths
@router.get("/{image_id}")
async def get_image(image_id: int, current_user: User = Depends(get_current_user)):
    """Get image details (own images only, or any image for admins)"""
    await verify_image_ownership(image_id, current_user)

    from api.database import get_db_connection

    async with get_db_connection() as db:
        cursor = await db.execute(
            """
            SELECT id, user_id, filename, slug, title, caption, description, alt_text,
                   tags, category, published, featured, available_for_sale, share_exif,
                   camera_make, camera_model, lens, focal_length, aperture,
                   shutter_speed, iso, date_taken, location,
                   width, height, aspect_ratio, created_at, updated_at,
                   ai_generated_title, ai_generated_caption, ai_generated_description,
                   ai_generated_alt_text, ai_generated_tags, ai_generated_category
            FROM images WHERE id = ?
        """,
            (image_id,),
        )

        row = await cursor.fetchone()

        if not row:
            raise HTTPException(404, "Image not found")

        address = await address_info(db, image_id)

        # Get variants
        cursor = await db.execute(
            """
            SELECT format, size, filename, width, height, file_size
            FROM image_variants WHERE image_id = ?
        """,
            (image_id,),
        )

        variants = await cursor.fetchall()

    return {
        "id": row[0],
        "user_id": row[1],
        "filename": row[2],
        "slug": row[3],
        "title": row[4],
        "caption": row[5],
        "description": row[6],
        "alt_text": row[7],
        "tags": row[8],
        "category": row[9],
        "published": bool(row[10]),
        "featured": bool(row[11]),
        "available_for_sale": bool(row[12]),
        "share_exif": bool(row[13]),
        "exif": {
            "camera_make": row[14],
            "camera_model": row[15],
            "lens": row[16],
            "focal_length": row[17],
            "aperture": row[18],
            "shutter_speed": row[19],
            "iso": row[20],
            "date_taken": row[21],
            "location": row[22],
        },
        "dimensions": {"width": row[23], "height": row[24], "aspect_ratio": row[25]},
        # Public page address: approved by the photographer, or /photo/<id> until then
        "address": address,
        "created_at": row[26],
        "updated_at": row[27],
        # AI disclosure: indicates which fields are AI-generated vs human-reviewed
        "ai_disclosure": {
            "title": bool(row[28]) if row[28] is not None else True,
            "caption": bool(row[29]) if row[29] is not None else True,
            "description": bool(row[30]) if row[30] is not None else True,
            "alt_text": bool(row[31]) if row[31] is not None else True,
            "tags": bool(row[32]) if row[32] is not None else True,
            "category": bool(row[33]) if row[33] is not None else True,
        },
        "variants": [
            {
                "format": v[0],
                "size": v[1],
                "filename": v[2],
                "width": v[3],
                "height": v[4],
                "file_size": v[5],
            }
            for v in variants
        ],
    }


@router.patch("/{image_id}")
async def update_image_metadata(
    image_id: int,
    metadata: ImageMetadataUpdate,
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """
    Update image metadata (title, caption, tags, etc.)

    Uses Pydantic ImageMetadataUpdate model for validation.

    A tracked AI field is marked human-reviewed (ai_generated_<field> = 0)
    only when its value actually changes. Forms send every field on save,
    and saving or publishing is not approval (ADR 0004); unchanged AI text
    stays marked until it is edited or approved via POST /{id}/approve.
    """
    await verify_image_ownership(image_id, current_user)

    from api.database import get_db_connection

    async with get_db_connection() as db:
        # Build update query dynamically based on provided fields
        # Convert Pydantic model to dict, excluding None values
        metadata_dict = metadata.dict(exclude_none=True)

        if not metadata_dict:
            raise HTTPException(400, "No valid fields to update")

        tracked_sent = [f for f in metadata_dict if f in AI_TRACKED_FIELDS]
        stored = {}
        if tracked_sent:
            cursor = await db.execute(
                f"SELECT {', '.join(tracked_sent)} FROM images WHERE id = ?", (image_id,)
            )
            row = await cursor.fetchone()
            stored = dict(zip(tracked_sent, row)) if row else {}

        updates = []
        values = []

        for field, value in metadata_dict.items():
            updates.append(f"{field} = ?")
            values.append(value)

            # A real edit makes the field the photographer's own
            if field in AI_TRACKED_FIELDS and _normalized(value, field) != _normalized(
                stored.get(field), field
            ):
                updates.append(f"{AI_TRACKED_FIELDS[field]} = ?")
                values.append(0)  # 0 = human-reviewed, no longer AI-generated

        values.append(image_id)

        query = (
            f"UPDATE images SET {', '.join(updates)}, updated_at = CURRENT_TIMESTAMP WHERE id = ?"
        )
        await db.execute(query, tuple(values))
        await db.commit()

    logger.info(
        f"Image metadata updated: {image_id}",
        extra={"context": {"image_id": image_id, "updated_fields": list(metadata_dict.keys())}},
    )

    return {"success": True, "image_id": image_id, "updated_fields": list(metadata_dict.keys())}


@router.delete("/{image_id}")
async def delete_image(
    image_id: int,
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """
    Soft-delete an image (own images only, or any image for admins).

    The image is marked deleted (deleted_at) and immediately excluded from
    all listings and lookups, but its DB row and files are not removed
    synchronously — see api.services.image_deletion for why, and
    api.cleanup for the periodic step that purges them after a grace
    period.
    """
    from api.services.image_deletion import soft_delete_image

    await verify_image_ownership(image_id, current_user)

    deleted = await soft_delete_image(image_id)
    if not deleted:
        raise HTTPException(404, "Image not found")

    return {"success": True, "image_id": image_id, "deleted": True}


@router.post("/{image_id}/reextract-exif")
async def reextract_exif(
    image_id: int,
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """
    Re-extract EXIF data from the original image file.
    Useful if original data was missing or corrupted.
    """
    from api.database import get_db_connection
    from api.services.exif import extract_exif

    await verify_image_ownership(image_id, current_user)

    context = {"image_id": image_id}
    logger.info(f"Re-extracting EXIF for image {image_id}", extra={"context": context})

    try:
        async with get_db_connection() as db:
            # Get image filename
            cursor = await db.execute("SELECT filename FROM images WHERE id = ?", (image_id,))
            row = await cursor.fetchone()

            if not row:
                error = not_found_error(
                    resource_type="image", resource_id=image_id, context=context
                )
                return JSONResponse(status_code=error.http_status, content=error.to_dict())

            filename = row[0]
            file_path = f"/app/assets/gallery/{filename}"

            # Re-extract EXIF
            exif_data = extract_exif(file_path)

            # Update database
            await db.execute(
                """
                UPDATE images SET
                    camera_make = ?,
                    camera_model = ?,
                    lens = ?,
                    focal_length = ?,
                    aperture = ?,
                    shutter_speed = ?,
                    iso = ?,
                    date_taken = ?,
                    location = ?,
                    width = ?,
                    height = ?,
                    aspect_ratio = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """,
                (
                    exif_data.get("camera_make"),
                    exif_data.get("camera_model"),
                    exif_data.get("lens"),
                    exif_data.get("focal_length"),
                    exif_data.get("aperture"),
                    exif_data.get("shutter_speed"),
                    exif_data.get("iso"),
                    exif_data.get("date_taken"),
                    exif_data.get("location"),
                    exif_data.get("width"),
                    exif_data.get("height"),
                    exif_data.get("aspect_ratio"),
                    image_id,
                ),
            )
            await db.commit()

            logger.info(f"EXIF re-extracted for image {image_id}", extra={"context": context})

            # Return updated EXIF data
            return {
                "success": True,
                "image_id": image_id,
                "exif": {
                    "camera": (
                        f"{exif_data.get('camera_make', '')} "
                        f"{exif_data.get('camera_model', '')}"
                    ).strip()
                    or None,
                    "lens": exif_data.get("lens"),
                    "focal_length": exif_data.get("focal_length"),
                    "aperture": exif_data.get("aperture"),
                    "shutter_speed": exif_data.get("shutter_speed"),
                    "iso": exif_data.get("iso"),
                    "date_taken": exif_data.get("date_taken"),
                    "location": exif_data.get("location"),
                    "aspect_ratio": exif_data.get("aspect_ratio"),
                },
                "width": exif_data.get("width"),
                "height": exif_data.get("height"),
            }

    except Exception as e:
        logger.error(f"Failed to re-extract EXIF: {e}", extra={"context": context}, exc_info=True)
        error = database_error(
            operation="reextract_exif",
            error_message=str(e),
            context=context,
            stack_trace=traceback.format_exc(),
        )
        return JSONResponse(status_code=error.http_status, content=error.to_dict())


@router.post("/{image_id}/regenerate-ai")
async def regenerate_ai_metadata(
    image_id: int,
    style: str = Form("balanced"),
    current_user: User = Depends(get_current_user),
    _csrf: str = Depends(verify_csrf_token),
):
    """
    Re-run Claude Vision analysis on an existing image.
    Generates new title, caption, tags, category.

    Args:
        image_id: The image to regenerate metadata for
        user_id: The user ID (for authorization)
        style: AI style - 'minimal', 'technical', 'balanced', 'documentary', or 'artistic'

    Cost: ~$0.01 per image (Claude Sonnet 5.5)
    """
    from api.database import get_db_connection
    from api.services.claude_vision import analyze_image

    # Validate style parameter
    valid_styles = ["minimal", "technical", "balanced", "documentary", "artistic"]
    if style not in valid_styles:
        style = "balanced"

    await verify_image_ownership(image_id, current_user)

    user_id = current_user.id
    context = {"image_id": image_id, "user_id": user_id, "style": style}
    logger.info(
        f"Regenerating AI metadata for image {image_id} with style '{style}'",
        extra={"context": context},
    )

    try:
        async with get_db_connection() as db:
            # Get image filename
            cursor = await db.execute("SELECT filename FROM images WHERE id = ?", (image_id,))
            row = await cursor.fetchone()

            if not row:
                error = not_found_error(
                    resource_type="image", resource_id=image_id, context=context
                )
                return JSONResponse(status_code=error.http_status, content=error.to_dict())

            filename = row[0]
            file_path = f"/app/assets/gallery/{filename}"

            # Re-run AI analysis with selected style
            ai_metadata, ai_error = await analyze_image(
                file_path, user_id=user_id, filename=filename, style=style
            )

            if ai_error:
                logger.warning(f"AI regeneration failed: {ai_error}", extra={"context": context})
                return JSONResponse(status_code=ai_error.http_status, content=ai_error.to_dict())

            # Update database with new AI metadata (preserving manual edits to EXIF)
            # Also reset ai_generated flags to 1 since this is fresh AI content
            await db.execute(
                """
                UPDATE images SET
                    title = ?,
                    caption = ?,
                    description = ?,
                    alt_text = ?,
                    tags = ?,
                    category = ?,
                    ai_generated_title = 1,
                    ai_generated_caption = 1,
                    ai_generated_description = 1,
                    ai_generated_alt_text = 1,
                    ai_generated_tags = 1,
                    ai_generated_category = 1,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """,
                (
                    ai_metadata.get("title"),
                    ai_metadata.get("caption"),
                    ai_metadata.get("description"),
                    ai_metadata.get("alt_text") or "",
                    (
                        ",".join(ai_metadata.get("tags", []))
                        if isinstance(ai_metadata.get("tags"), list)
                        else ai_metadata.get("tags")
                    ),
                    ai_metadata.get("category"),
                    image_id,
                ),
            )
            await db.commit()

            logger.info(f"AI metadata regenerated for image {image_id}", extra={"context": context})

            return {
                "success": True,
                "image_id": image_id,
                "title": ai_metadata.get("title"),
                "caption": ai_metadata.get("caption"),
                "alt_text": ai_metadata.get("alt_text") or "",
                "description": ai_metadata.get("description"),
                "tags": ai_metadata.get("tags"),
                "category": ai_metadata.get("category"),
            }

    except Exception as e:
        logger.error(
            f"Failed to regenerate AI metadata: {e}", extra={"context": context}, exc_info=True
        )
        error = database_error(
            operation="regenerate_ai",
            error_message=str(e),
            context=context,
            stack_trace=traceback.format_exc(),
        )
        return JSONResponse(status_code=error.http_status, content=error.to_dict())
