"""Shared fixtures for Stork API tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stork.app import create_app
from stork.effects import FakeClock, FakeEnv, FakeSmtpTransport


def make_test_env(tmp_path: Path, **overrides: str) -> FakeEnv:
    values = {
        "STORK_DATA": str(tmp_path / "data"),
        "STORK_INVITE_TOKEN": "test-invite-token",
        "STORK_ADMIN_TOKEN": "test-admin-token",
        "STORK_COOKIE_SECURE": "false",
        "STORK_IDEAS_TO": "idobkin@gmail.com",
    }
    values.update(overrides)
    return FakeEnv(values)


@pytest.fixture()
def client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(
        env=make_test_env(tmp_path),
        clock=FakeClock(),
        smtp=FakeSmtpTransport(),
    )
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.state.store.close()


@pytest.fixture()
def family_board(client: TestClient) -> dict:
    """Bootstrap Family board id (from STORK_INVITE_TOKEN)."""
    res = client.get("/api/resolve", params={"invite": "test-invite-token"})
    assert res.status_code == 200
    return res.json()


@pytest.fixture()
def authed(client: TestClient, family_board: dict) -> TestClient:
    res = client.post(
        "/api/session",
        json={"board_id": family_board["id"], "display_name": "Aunt Mira"},
    )
    assert res.status_code == 200
    return client
