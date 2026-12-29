"""Originals go only to their signed-in owner; WebP variants are public (ADR 0006)."""

import pytest

import api.routes.gallery_files as gallery_files

ORIGINAL = b"\xff\xd8 exactly as uploaded \xff\xd9"
URL = "/assets/gallery/liam_test_image.jpg"  # photo 2 in conftest, owned by Liam


@pytest.fixture(autouse=True)
def photo_folder(tmp_path, monkeypatch):
    (tmp_path / "liam_test_image.jpg").write_bytes(ORIGINAL)
    (tmp_path / "liam_test_image_full.webp").write_bytes(b"variant")
    (tmp_path / "not_in_database.jpg").write_bytes(ORIGINAL)
    monkeypatch.setattr(gallery_files, "GALLERY_DIR", tmp_path)


@pytest.mark.asyncio
async def test_visitors_get_variants_but_not_originals(client):
    assert (await client.get("/assets/gallery/liam_test_image_full.webp")).content == b"variant"
    for method in ("GET", "HEAD"):
        assert (await client.request(method, URL)).status_code == 401
    # No hint about which originals exist
    assert (await client.get("/assets/gallery/no_such_photo.jpg")).status_code == 401
    assert (await client.get("/assets/gallery/no_such.webp")).status_code == 404


@pytest.mark.asyncio
async def test_owner_downloads_the_exact_upload(client, auth_headers_liam):
    response = await client.get(URL, headers=auth_headers_liam)
    assert response.status_code == 200
    assert response.content == ORIGINAL
    assert "attachment" in response.headers["content-disposition"]
    assert "no-store" in response.headers["cache-control"]


@pytest.mark.asyncio
async def test_other_accounts_cannot_even_admins(client, auth_headers_adrian):
    assert (await client.get(URL, headers=auth_headers_adrian)).status_code == 404


@pytest.mark.asyncio
async def test_only_files_belonging_to_a_photo(client, auth_headers_liam):
    for name in ("not_in_database.jpg", "..%2Fgallery.db", ".liam_test_image.jpg"):
        response = await client.get(f"/assets/gallery/{name}", headers=auth_headers_liam)
        assert response.status_code == 404, name
