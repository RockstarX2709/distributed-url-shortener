from concurrent.futures import ThreadPoolExecutor


def test_url_crud_pagination_filtering_and_rbac(client, user_headers, other_user_headers, admin_headers):
    # Create multiple URLs
    created_codes = []
    for idx in range(5):
        res = client.post(
            "/api/urls",
            json={
                "long_url": f"https://example.com/page/{idx}",
                "title": f"Link {idx}",
                "redirect_type": 302 if idx % 2 == 0 else 307,
            },
            headers=user_headers,
        )
        assert res.status_code == 201
        created_codes.append(res.json()["short_code"])

    # Pagination
    page1 = client.get("/api/urls?page=1&page_size=2", headers=user_headers)
    assert page1.status_code == 200
    body = page1.json()
    assert body["total"] == 5
    assert body["total_pages"] == 3
    assert len(body["items"]) == 2

    # Search
    search_res = client.get("/api/urls?search=Link%203", headers=user_headers)
    assert search_res.status_code == 200
    assert search_res.json()["total"] == 1

    # User isolation: Bob cannot list, read, update, or delete Alice's links
    bob_list = client.get("/api/urls", headers=other_user_headers)
    assert bob_list.status_code == 200
    assert bob_list.json()["total"] == 0

    target = created_codes[0]
    assert client.get(f"/api/urls/{target}", headers=other_user_headers).status_code == 403
    assert (
        client.patch(
            f"/api/urls/{target}",
            json={"long_url": "https://evil.example.com"},
            headers=other_user_headers,
        ).status_code
        == 403
    )
    assert client.delete(f"/api/urls/{target}", headers=other_user_headers).status_code == 403

    # Admin can inspect all URLs
    admin_list = client.get("/api/urls", headers=admin_headers)
    assert admin_list.status_code == 200
    assert admin_list.json()["total"] == 5


def test_concurrent_url_creation_and_alias_collision(client, user_headers):
    def create_random(i: int):
        return client.post(
            "/api/urls",
            json={"long_url": f"https://example.com/concurrent/{i}"},
            headers=user_headers,
        )

    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(create_random, range(20)))

    assert all(r.status_code == 201 for r in responses)
    codes = {r.json()["short_code"] for r in responses}
    assert len(codes) == 20

    # Concurrent custom alias collision -> exactly 1 succeeds (201), others return 409
    def create_same_alias(_):
        return client.post(
            "/api/urls",
            json={"long_url": "https://example.com/race", "custom_alias": "race-alias"},
            headers=user_headers,
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        alias_responses = list(pool.map(create_same_alias, range(8)))

    statuses = [r.status_code for r in alias_responses]
    assert statuses.count(201) == 1
    assert statuses.count(409) == 7
