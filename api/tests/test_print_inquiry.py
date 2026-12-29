"""The photo page's print inquiry: names the photo, and only on sites that take them."""

import html
import re
from urllib.parse import parse_qs, urlsplit

import pytest

from api.database import get_db_connection

ADRIAN_SITE = {"Host": "adrian.hensler.photography"}
LIAM_SITE = {"Host": "liam.hensler.photography"}
TITLE = 'Fog & "Light" <b>?subject=x'


@pytest.fixture
async def published(test_db):
    """Both photographers' photos, published, with a variant so pages render."""
    async with get_db_connection() as db:
        await db.execute("DELETE FROM image_variants")
        await db.execute(
            "INSERT INTO image_variants (image_id, format, size, filename, width, height) "
            "SELECT id, 'webp', 'large', 'large_' || id || '.webp', 1200, 900 FROM images"
        )
        await db.execute("UPDATE images SET published = 1, title = ?", (TITLE,))
        await db.commit()


def _hrefs(page: str):
    return [html.unescape(h) for h in re.findall(r'href="(mailto:[^"]*)"', page)]


@pytest.mark.asyncio
async def test_inquiry_names_the_photo_and_its_page(client, published):
    response = await client.get("/photo/1", headers=ADRIAN_SITE)
    assert response.status_code == 200
    hrefs = _hrefs(response.text)
    assert hrefs and len(set(hrefs)) == 1

    link = urlsplit(hrefs[0])
    fields = parse_qs(link.query)
    assert link.path == "adrianhensler@gmail.com"
    # A title can't add or replace fields of the email
    assert set(fields) == {"subject", "body"}
    assert fields["subject"] == [f"Print inquiry: {TITLE}"]
    assert "https://adrian.hensler.photography/photo/1" in fields["body"][0]


@pytest.mark.asyncio
async def test_sites_without_print_inquiries_show_no_address(client, published):
    async with get_db_connection() as db:
        cursor = await db.execute(
            "SELECT i.id, u.email FROM images i JOIN users u ON u.id = i.user_id "
            "WHERE u.subdomain = 'liam'"
        )
        image_id, email = await cursor.fetchone()

    response = await client.get(f"/photo/{image_id}", headers=LIAM_SITE)
    assert response.status_code == 200
    assert _hrefs(response.text) == []
    assert "Ask about a print" not in response.text
    # The sign-in address is private
    assert email not in response.text
