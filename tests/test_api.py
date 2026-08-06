"""API tests for Stork MVP."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["ok"] is True


def test_session_rejects_bad_invite(client: TestClient) -> None:
    res = client.post("/api/session", json={"invite": "nope", "display_name": "Ilia"})
    assert res.status_code == 403


def test_names_require_session(client: TestClient) -> None:
    res = client.get("/api/names")
    assert res.status_code == 401


def test_add_vote_and_rank(authed: TestClient) -> None:
    a = authed.post(
        "/api/names",
        json={
            "kind": "first",
            "spelling": "Noa",
            "locales": {
                "he": {"pronunciation": "No-ah", "origin": "Hebrew", "meaning": "motion / movement"},
                "en": {"pronunciation": "NO-uh", "origin": "Hebrew", "meaning": "movement"},
            },
        },
    )
    assert a.status_code == 200
    noa_id = a.json()["id"]

    b = authed.post("/api/names", json={"kind": "first", "spelling": "Levi"})
    assert b.status_code == 200
    levi_id = b.json()["id"]

    assert authed.post(f"/api/names/{noa_id}/vote", json={"value": 1}).status_code == 200
    assert authed.post(f"/api/names/{levi_id}/vote", json={"value": -1}).status_code == 200

    listed = authed.get("/api/names?kind=first").json()["items"]
    assert [n["spelling"] for n in listed] == ["Noa", "Levi"]
    assert listed[0]["score"] == 1
    assert listed[0]["my_vote"] == 1
    assert listed[1]["score"] == -1

    # clear vote
    cleared = authed.post(f"/api/names/{noa_id}/vote", json={"value": 0})
    assert cleared.status_code == 200
    assert cleared.json()["my_vote"] is None
    assert cleared.json()["score"] == 0


def test_duplicate_name_rejected(authed: TestClient) -> None:
    assert authed.post("/api/names", json={"kind": "first", "spelling": "Maya"}).status_code == 200
    dup = authed.post("/api/names", json={"kind": "first", "spelling": "maya"})
    assert dup.status_code == 400


def test_middle_names_separate(authed: TestClient) -> None:
    assert authed.post("/api/names", json={"kind": "first", "spelling": "Ari"}).status_code == 200
    assert authed.post("/api/names", json={"kind": "middle", "spelling": "Ari"}).status_code == 200
    first = authed.get("/api/names?kind=first").json()["items"]
    middle = authed.get("/api/names?kind=middle").json()["items"]
    assert len(first) == 1
    assert len(middle) == 1


def test_patch_locales(authed: TestClient) -> None:
    created = authed.post("/api/names", json={"kind": "first", "spelling": "Eden"}).json()
    patched = authed.patch(
        f"/api/names/{created['id']}",
        json={"locales": {"ru": {"pronunciation": "Э-ден", "origin": "иврит", "meaning": "рай"}}},
    )
    assert patched.status_code == 200
    assert patched.json()["locales"]["ru"]["meaning"] == "рай"


def test_admin_delete(authed: TestClient) -> None:
    created = authed.post("/api/names", json={"kind": "first", "spelling": "Temp"}).json()
    denied = authed.delete(f"/api/names/{created['id']}")
    assert denied.status_code == 403
    ok = authed.delete(f"/api/names/{created['id']}", headers={"X-Stork-Admin": "test-admin-token"})
    assert ok.status_code == 200
    assert authed.get("/api/names?kind=first").json()["items"] == []


def test_second_voter_ranking(client: TestClient, authed: TestClient) -> None:
    name = authed.post("/api/names", json={"kind": "first", "spelling": "Shai"}).json()
    authed.post(f"/api/names/{name['id']}/vote", json={"value": 1})

    other = client.post(
        "/api/session",
        json={"invite": "test-invite-token", "display_name": "Uncle Dan"},
    )
    assert other.status_code == 200
    client.post(f"/api/names/{name['id']}/vote", json={"value": 1})
    listed = client.get("/api/names?kind=first").json()["items"]
    assert listed[0]["score"] == 2
    assert listed[0]["vote_count"] == 2


def test_header_auth_without_cookies(client: TestClient) -> None:
    headers = {
        "X-Stork-Invite": "test-invite-token",
        "X-Stork-Display-Name": "Seed Bot",
    }
    res = client.post(
        "/api/names",
        headers=headers,
        json={"kind": "first", "spelling": "HeaderOnly"},
    )
    assert res.status_code == 200
    listed = client.get("/api/names?kind=first", headers=headers)
    assert listed.status_code == 200
    assert any(n["spelling"] == "HeaderOnly" for n in listed.json()["items"])
