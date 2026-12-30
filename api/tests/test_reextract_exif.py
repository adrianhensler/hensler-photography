"""Re-extracting EXIF replaces only what the file holds, and says what it found."""

from pathlib import Path

import piexif
import pytest
from PIL import Image

from api.database import get_db_connection
from api.services import exif as exif_service

URL = "/api/images/1/reextract-exif"
TYPED = {
    "camera_make": "Typed",
    "camera_model": "Camera",
    "lens": "Typed lens",
    "aperture": "f/9.9",
    "date_taken": "2026-10-06",
    "location": "Halifax",
}


@pytest.fixture
async def original(test_db, tmp_path, monkeypatch):
    """Photo 1 with typed details; returns a function that writes its file."""
    real = exif_service.extract_exif
    monkeypatch.setattr(exif_service, "extract_exif", lambda p: real(str(tmp_path / Path(p).name)))
    async with get_db_connection() as db:
        await db.execute(
            f"UPDATE images SET {', '.join(f'{c} = ?' for c in TYPED)} WHERE id = 1",
            tuple(TYPED.values()),
        )
        await db.commit()

    def write(exif: dict):
        path = tmp_path / "adrian_test_image.jpg"
        Image.new("RGB", (40, 20)).save(path, exif=piexif.dump(exif))

    return write


async def _stored() -> dict:
    async with get_db_connection() as db:
        cursor = await db.execute(f"SELECT {', '.join(TYPED)} FROM images WHERE id = 1")
        return dict(zip(TYPED, await cursor.fetchone()))


@pytest.mark.asyncio
async def test_a_file_without_camera_data_changes_nothing(client, original, auth_headers_adrian):
    original({"0th": {piexif.ImageIFD.Software: b"ACDSee Ultimate 2026"}})
    response = await client.post(URL, headers=auth_headers_adrian)
    assert response.status_code == 200
    assert response.json()["found"] == []
    assert await _stored() == TYPED


@pytest.mark.asyncio
async def test_details_in_the_file_replace_only_their_own_fields(
    client, original, auth_headers_adrian
):
    original(
        {
            "0th": {piexif.ImageIFD.Model: b"Canon EOS RP"},
            "Exif": {piexif.ExifIFD.FNumber: (4, 1)},
        }
    )
    body = (await client.post(URL, headers=auth_headers_adrian)).json()
    assert set(body["found"]) == {"camera_model", "aperture"}
    # The typed make belonged to another camera
    expected = {
        **TYPED,
        "camera_make": None,
        "camera_model": "Canon EOS RP",
        "aperture": "f/4.0",
    }
    assert await _stored() == expected
    assert body["exif"]["camera"] == "Canon EOS RP"
    # Not in the file, so an open form must not be told to change it
    assert body["exif"]["lens"] is None


@pytest.mark.asyncio
async def test_a_missing_file_is_an_error(client, original, auth_headers_adrian):
    response = await client.post(URL, headers=auth_headers_adrian)
    assert response.status_code == 404
    assert await _stored() == TYPED
