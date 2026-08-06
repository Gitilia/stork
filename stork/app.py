"""Stork HTTP API + invite-gated family UI."""

from __future__ import annotations

import hashlib
import os
import secrets
from pathlib import Path
from typing import Any

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from stork.db import KINDS, LANGS, Store

DATA_DIR = Path(os.environ.get("STORK_DATA", "./data"))
INVITE_TOKEN = os.environ.get("STORK_INVITE_TOKEN", "").strip()
ADMIN_TOKEN = os.environ.get("STORK_ADMIN_TOKEN", "").strip()
COOKIE_SECURE = os.environ.get("STORK_COOKIE_SECURE", "false").lower() in {"1", "true", "yes"}
STATIC = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Stork", docs_url=None, redoc_url=None)
store = Store(DATA_DIR / "stork.sqlite3")

if STATIC.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")


class LocaleIn(BaseModel):
    pronunciation: str = ""
    origin: str = ""
    meaning: str = ""


class NameIn(BaseModel):
    kind: str = Field(pattern="^(first|middle)$")
    spelling: str = Field(min_length=1, max_length=80)
    locales: dict[str, LocaleIn] = Field(default_factory=dict)


class LocalesPatch(BaseModel):
    locales: dict[str, LocaleIn]


class VoteIn(BaseModel):
    value: int = Field(ge=-1, le=1)


class SessionIn(BaseModel):
    invite: str = Field(min_length=1, max_length=200)
    display_name: str = Field(min_length=1, max_length=80)


def _require_invite_configured() -> None:
    if not INVITE_TOKEN:
        raise HTTPException(503, "STORK_INVITE_TOKEN not configured")


def _invite_ok(invite: str | None) -> bool:
    _require_invite_configured()
    return bool(invite) and secrets.compare_digest(invite, INVITE_TOKEN)


def _session(
    stork_invite: str | None = Cookie(default=None),
    stork_voter: str | None = Cookie(default=None),
    stork_name: str | None = Cookie(default=None),
    x_stork_invite: str | None = Header(default=None),
    x_stork_display_name: str | None = Header(default=None),
    x_stork_voter: str | None = Header(default=None),
) -> dict[str, str]:
    invite = x_stork_invite or stork_invite
    if not _invite_ok(invite):
        raise HTTPException(401, "Invite required")
    voter = (x_stork_voter or stork_voter or "").strip()
    name = (x_stork_display_name or stork_name or "").strip()
    if name and not voter:
        # API/script clients without cookies (e.g. seed over HTTP while Secure cookies are on).
        digest = hashlib.sha256(name.lower().encode()).hexdigest()[:24]
        voter = f"hdr-{digest}"
    if not voter or not name:
        raise HTTPException(401, "Session required — open the invite link and enter your name")
    return {"voter_key": voter, "display_name": name}


def _admin(
    x_stork_admin: str | None = Header(default=None),
) -> None:
    if not ADMIN_TOKEN:
        raise HTTPException(503, "Admin not configured")
    if not x_stork_admin or not secrets.compare_digest(x_stork_admin, ADMIN_TOKEN):
        raise HTTPException(403, "Admin token required")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "stork"}


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    return {
        "langs": list(LANGS),
        "kinds": list(KINDS),
        "invite_required": True,
    }


@app.post("/api/session")
def create_session(body: SessionIn, response: Response) -> dict[str, Any]:
    if not _invite_ok(body.invite.strip()):
        raise HTTPException(403, "Invalid invite")
    voter = secrets.token_urlsafe(16)
    display = body.display_name.strip()
    cookie_kwargs: dict[str, Any] = {
        "httponly": True,
        "samesite": "lax",
        "secure": COOKIE_SECURE,
        "max_age": 60 * 60 * 24 * 400,
        "path": "/",
    }
    response.set_cookie("stork_invite", INVITE_TOKEN, **cookie_kwargs)
    response.set_cookie("stork_voter", voter, **cookie_kwargs)
    response.set_cookie("stork_name", display, **{**cookie_kwargs, "httponly": False})
    return {"ok": True, "display_name": display}


@app.get("/api/session")
def get_session(
    stork_invite: str | None = Cookie(default=None),
    stork_voter: str | None = Cookie(default=None),
    stork_name: str | None = Cookie(default=None),
    x_stork_invite: str | None = Header(default=None),
) -> dict[str, Any]:
    invite = x_stork_invite or stork_invite
    authed = _invite_ok(invite) if INVITE_TOKEN else False
    return {
        "authenticated": authed and bool(stork_voter) and bool(stork_name),
        "display_name": stork_name or "",
        "has_invite": authed,
    }


@app.get("/api/names")
def list_names(kind: str = "first", session: dict[str, str] = Depends(_session)) -> dict[str, Any]:
    if kind not in KINDS:
        raise HTTPException(400, "kind must be first or middle")
    return {"items": store.list_names(kind, voter_key=session["voter_key"])}


@app.post("/api/names")
def add_name(body: NameIn, session: dict[str, str] = Depends(_session)) -> dict[str, Any]:
    locales = {k: v.model_dump() for k, v in body.locales.items()}
    try:
        return store.add_name(
            kind=body.kind,
            spelling=body.spelling,
            created_by=session["display_name"],
            locales=locales,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.patch("/api/names/{name_id}")
def patch_name(
    name_id: int,
    body: LocalesPatch,
    session: dict[str, str] = Depends(_session),
) -> dict[str, Any]:
    _ = session
    locales = {k: v.model_dump() for k, v in body.locales.items()}
    updated = store.update_locales(name_id, locales)
    if not updated:
        raise HTTPException(404, "Name not found")
    return updated


@app.post("/api/names/{name_id}/vote")
def vote_name(
    name_id: int,
    body: VoteIn,
    session: dict[str, str] = Depends(_session),
) -> dict[str, Any]:
    try:
        updated = store.vote(
            name_id=name_id,
            voter_key=session["voter_key"],
            voter_name=session["display_name"],
            value=body.value,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not updated:
        raise HTTPException(404, "Name not found")
    return updated


@app.delete("/api/names/{name_id}")
def delete_name(name_id: int, _: None = Depends(_admin)) -> dict[str, Any]:
    if not store.delete_name(name_id):
        raise HTTPException(404, "Name not found")
    return {"ok": True}


@app.get("/")
def home() -> FileResponse:
    index = STATIC / "index.html"
    if not index.is_file():
        raise HTTPException(404, "UI missing")
    return FileResponse(index)
