"""The photographer's order for featured photos: saved whole, and only for their own."""

import pytest

from api.database import get_db_connection

URL = "/api/images/featured-order"


@pytest.fixture
async def featured(test_db):
    """Adrian's photos 1, 3, 4 and 5, all featured and published; Liam's is 2."""
    async with get_db_connection() as db:
        for image_id in (3, 4, 5):
            await db.execute(
                "INSERT INTO images (id, user_id, filename, slug, title, published, created_at) "
                "VALUES (?, 1, ?, ?, 'Photo', 1, ?)",
                (image_id, f"p{image_id}.jpg", f"p{image_id}", f"2030-01-0{image_id} 00:00:00"),
            )
        await db.execute("UPDATE images SET featured = 1")
        await db.commit()


async def _positions(client, user_id=1):
    response = await client.get(f"/api/gallery/published?user_id={user_id}")
    return {i["id"]: i["featured_position"] for i in response.json()["images"]}


@pytest.mark.asyncio
async def test_order_is_saved_and_replaced_whole(client, featured, auth_headers_adrian):
    for ids in ([4, 1, 5, 3], [4, 1, 5, 3], [5, 4]):
        response = await client.post(URL, headers=auth_headers_adrian, json={"image_ids": ids})
        assert response.status_code == 200
        expected = {1: 0, 3: 0, 4: 0, 5: 0} | {i: n for n, i in enumerate(ids, start=1)}
        assert await _positions(client) == expected

    listing = await client.get("/api/images/list?user_id=1", headers=auth_headers_adrian)
    assert {i["id"]: i["featured_position"] for i in listing.json()["images"]}[5] == 1


@pytest.mark.asyncio
async def test_the_published_list_stays_newest_first(client, featured, auth_headers_adrian):
    await client.post(URL, headers=auth_headers_adrian, json={"image_ids": [3, 1, 4, 5]})
    response = await client.get("/api/gallery/published?user_id=1")
    ids = [i["id"] for i in response.json()["images"]]
    assert [i for i in ids if i != 1] == [5, 4, 3]


@pytest.mark.asyncio
async def test_bad_lists_change_nothing(client, featured, auth_headers_adrian):
    await client.post(URL, headers=auth_headers_adrian, json={"image_ids": [4, 1]})
    before = await _positions(client)
    async with get_db_connection() as db:
        await db.execute("UPDATE images SET featured = 0 WHERE id = 3")
        await db.commit()

    # Twice the same, someone else's (even for an admin), not featured, unknown
    for ids, status in (([1, 1], 400), ([1, 2], 409), ([1, 3], 409), ([1, 99], 409)):
        response = await client.post(URL, headers=auth_headers_adrian, json={"image_ids": ids})
        assert response.status_code == status
        assert await _positions(client) == before


@pytest.mark.asyncio
async def test_photographers_only_change_their_own(client, featured, auth_headers_liam):
    response = await client.post(URL, headers=auth_headers_liam, json={"image_ids": [2]})
    assert response.status_code == 200
    assert await _positions(client, 2) == {2: 1}
    assert set((await _positions(client)).values()) == {0}


@pytest.mark.asyncio
async def test_needs_sign_in_and_csrf(client, featured, auth_headers_adrian):
    assert (await client.post(URL, json={"image_ids": [1]})).status_code in (401, 403)
    cookie_only = {"Cookie": auth_headers_adrian["Cookie"]}
    response = await client.post(URL, headers=cookie_only, json={"image_ids": [1]})
    assert response.status_code == 403
