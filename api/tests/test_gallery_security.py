"""
Photographers can only read and change their own photos, never each other's.

conftest.py seeds photo 1 (Adrian's) and photo 2 (Liam's). Every request here
carries a valid session and CSRF token, so a refusal comes from the ownership
check. Other people's photos answer 404, not 403, so ids reveal nothing.
"""

import pytest

ADRIANS = 1
LIAMS = 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method, path, options",
    [
        ("GET", "", {}),
        ("PATCH", "", {"json": {"title": "Changed by Liam"}}),
        ("DELETE", "", {}),
        ("POST", "/publish?published=false", {}),
        ("POST", "/featured", {}),
        ("POST", "/exif-sharing", {}),
        ("POST", "/approve", {}),
        ("POST", "/address", {"json": {"address": "taken-over"}}),
        ("POST", "/reextract-exif", {}),
        ("POST", "/regenerate-ai", {"data": {"style": "balanced"}}),
    ],
)
async def test_another_photographers_photo_is_out_of_reach(
    client, auth_headers_liam, auth_headers_adrian, method, path, options
):
    url = f"/api/images/{ADRIANS}"
    before = (await client.get(url, headers=auth_headers_adrian)).json()

    response = await client.request(method, url + path, headers=auth_headers_liam, **options)

    assert response.status_code == 404
    after = await client.get(url, headers=auth_headers_adrian)
    assert after.status_code == 200
    assert after.json() == before


@pytest.mark.asyncio
async def test_own_photo_can_be_edited(client, auth_headers_liam):
    url = f"/api/images/{LIAMS}"
    response = await client.patch(url, headers=auth_headers_liam, json={"title": "Updated by Liam"})
    assert response.status_code == 200
    assert (await client.get(url, headers=auth_headers_liam)).json()["title"] == "Updated by Liam"


@pytest.mark.asyncio
async def test_console_list_ignores_a_requested_user_id(client, auth_headers_liam):
    response = await client.get("/api/images/list?user_id=1", headers=auth_headers_liam)
    assert [image["id"] for image in response.json()["images"]] == [LIAMS]


@pytest.mark.asyncio
async def test_public_gallery_is_per_photographer(client):
    response = await client.get("/api/gallery/published?user_id=2")
    assert [image["id"] for image in response.json()["images"]] == [LIAMS]


@pytest.mark.asyncio
async def test_missing_photo_and_signed_out(client, auth_headers_liam):
    missing = await client.patch(
        "/api/images/99999", headers=auth_headers_liam, json={"title": "Test"}
    )
    assert missing.status_code == 404
    signed_out = await client.patch(f"/api/images/{LIAMS}", json={"title": "Test"})
    assert signed_out.status_code == 401


@pytest.mark.asyncio
async def test_old_admin_upload_page_redirects(client):
    response = await client.get("/admin/upload")
    assert response.status_code == 307
    assert response.headers["location"] == "/manage/upload"
