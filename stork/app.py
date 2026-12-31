"""Stork HTTP API + shareable multi-board family UI."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any

from fastapi import Cookie, Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from stork.audio import ext_for_content_type, sniff_audio
from stork.db import LANGS, MAX_COLUMNS, Store
from stork.effects import (
    DEFAULT_CLOCK,
    DEFAULT_ENV,
    DEFAULT_SMTP,
    Clock,
    Env,
    SmtpTransport,
)
from stork.mail import send_idea_email, smtp_configured
from stork.names_corpus import SpinFilters
from stork.names_corpus import meta as generator_meta
from stork.names_corpus import spin as generator_spin
from stork.rate_limit import RateLimiter

STATIC = Path(__file__).resolve().parent.parent / "static"

ALLOWED_AUDIO = {
    "audio/webm",
    "audio/ogg",
    "audio/mp4",
    "audio/mpeg",
    "audio/wav",
    "audio/x-m4a",
    "audio/aac",
    "video/webm",
}


def _env_int(name: str, default: int, *, env: Env) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


class LocaleIn(BaseModel):
    pronunciation: str = ""
    origin: str = ""
    meaning: str = ""


class NameIn(BaseModel):
    kind: str = Field(pattern=r"^c[1-4]$")
    spelling: str = Field(min_length=1, max_length=80)
    significance: str = Field(default="", max_length=500)
    nicknames: str = Field(default="", max_length=200)
    locales: dict[str, LocaleIn] = Field(default_factory=dict)
    # Simplified suggest-form fields — shared origin/meaning; optional script forms.
    origin: str = Field(default="", max_length=200)
    meaning: str = Field(default="", max_length=500)
    form_ru: str = Field(default="", max_length=200)
    form_he: str = Field(default="", max_length=200)


class ColumnPatch(BaseModel):
    label: str = Field(default="", max_length=40)


class NamePatch(BaseModel):
    locales: dict[str, LocaleIn] = Field(default_factory=dict)
    significance: str | None = Field(default=None, max_length=500)
    nicknames: str | None = Field(default=None, max_length=200)


class MoveIn(BaseModel):
    kind: str = Field(pattern=r"^c[1-4]$")


class GeneratorSpinIn(BaseModel):
    mode: str = Field(default="draw", pattern=r"^(draw|remix)$")
    regions: list[str] = Field(default_factory=list, max_length=12)
    length: int | None = Field(default=None, ge=1, le=40)
    min_length: int | None = Field(default=None, ge=1, le=40)
    max_length: int | None = Field(default=None, ge=1, le=40)
    contains: str = Field(default="", max_length=40)
    starts_with: str = Field(default="", max_length=20)
    ends_with: str = Field(default="", max_length=20)
    gender: str | None = Field(default=None, pattern=r"^(f|m|u)$")


class VoteIn(BaseModel):
    value: int = Field(ge=-1, le=1)


class SessionIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)
    board_id: str | None = Field(default=None, max_length=64)
    invite: str | None = Field(default=None, max_length=200)


class BoardCreatePublic(BaseModel):
    title: str = Field(default="Name board", min_length=1, max_length=80)


class BoardCreate(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    invite: str | None = Field(default=None, max_length=200)


class BoardPatch(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class IdeaIn(BaseModel):
    idea: str = Field(min_length=3, max_length=2000)
    from_name: str = Field(default="", max_length=80)


def create_app(
    *,
    env: Env = DEFAULT_ENV,
    clock: Clock = DEFAULT_CLOCK,
    smtp: SmtpTransport = DEFAULT_SMTP,
) -> FastAPI:
    """Build a Stork FastAPI app wired to explicit Env, Clock, and SmtpTransport capabilities."""
    data_dir = Path(env.get("STORK_DATA", "./data"))
    invite_token = env.get("STORK_INVITE_TOKEN", "").strip()
    admin_token = env.get("STORK_ADMIN_TOKEN", "").strip()
    cookie_secure = env.get("STORK_COOKIE_SECURE", "false").lower() in {"1", "true", "yes"}
    public_base = env.get("STORK_PUBLIC_URL", "https://stork.levkin.ca").rstrip("/")
    readonly_board_ids = {
        x.strip() for x in env.get("STORK_READONLY_BOARD_IDS", "").split(",") if x.strip()
    }
    max_upload_bytes = _env_int("STORK_MAX_UPLOAD_BYTES", 5 * 1024 * 1024, env=env)
    orphan_board_hours = _env_int("STORK_ORPHAN_BOARD_HOURS", 48, env=env)

    app_instance = FastAPI(title="Stork", docs_url=None, redoc_url=None, openapi_url=None)
    app_store = Store(
        data_dir / "stork.sqlite3",
        bootstrap_invite=invite_token,
        bootstrap_title="Family",
        clock=clock,
    )
    app_limiter = RateLimiter(env=env, clock=clock)

    app_instance.state.store = app_store
    app_instance.state.limiter = app_limiter
    app_instance.state.env = env
    app_instance.state.clock = clock
    app_instance.state.smtp = smtp

    if STATIC.is_dir():
        app_instance.mount("/static", StaticFiles(directory=STATIC), name="static")

    def _admin(
        x_stork_admin: str | None = Header(default=None),
    ) -> None:
        if not admin_token:
            raise HTTPException(503, "Admin not configured")
        if not x_stork_admin or not secrets.compare_digest(x_stork_admin, admin_token):
            raise HTTPException(403, "Admin token required")

    def _client_ip(request: Request) -> str:
        forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if forwarded:
            return forwarded
        if request.client and request.client.host:
            return request.client.host
        return "unknown"

    def _rate_limit(request: Request, action: str) -> None:
        allowed, retry_after = app_limiter.check(action, _client_ip(request))
        if not allowed:
            raise HTTPException(
                429,
                "Too many requests — try again later",
                headers={"Retry-After": str(retry_after)},
            )

    def _is_readonly(board_id: str) -> bool:
        return board_id in readonly_board_ids

    def _assert_writable(board_id: str) -> None:
        if _is_readonly(board_id):
            raise HTTPException(403, "This board is read-only")

    def _board_url(board_id: str) -> str:
        return f"{public_base}/b/{board_id}"

    def _board_public(board: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": board["id"],
            "title": board["title"],
            "url": _board_url(board["id"]),
            "readonly": _is_readonly(board["id"]),
        }

    def _resolve_board(
        board_id: str | None = None,
        invite: str | None = None,
    ) -> dict[str, Any]:
        board_id = (board_id or "").strip()
        invite = (invite or "").strip()
        if board_id:
            board = app_store.find_board(board_id)
            if board:
                return board
        if invite:
            board = app_store.find_board_by_invite(invite)
            if board:
                return board
        raise HTTPException(404, "Board not found")

    def _session(
        stork_board: str | None = Cookie(default=None),
        stork_invite: str | None = Cookie(default=None),
        stork_voter: str | None = Cookie(default=None),
        stork_name: str | None = Cookie(default=None),
        x_stork_board: str | None = Header(default=None),
        x_stork_invite: str | None = Header(default=None),
        x_stork_display_name: str | None = Header(default=None),
        x_stork_voter: str | None = Header(default=None),
    ) -> dict[str, str]:
        board = _resolve_board(
            board_id=x_stork_board or stork_board,
            invite=x_stork_invite or stork_invite,
        )
        voter = (x_stork_voter or stork_voter or "").strip()
        name = (x_stork_display_name or stork_name or "").strip()
        if not voter or not name:
            raise HTTPException(401, "Session required — enter your name on this board")
        return {
            "voter_key": voter,
            "display_name": name,
            "board_id": board["id"],
            "board_title": board["title"],
        }

    def _cookie_kwargs() -> dict[str, Any]:
        return {
            "httponly": True,
            "samesite": "lax",
            "secure": cookie_secure,
            "max_age": 60 * 60 * 24 * 400,
            "path": "/",
        }

    def _protected_board_ids() -> set[str]:
        protect = set(readonly_board_ids)
        if invite_token:
            family = app_store.find_board_by_invite(invite_token)
            if family:
                protect.add(family["id"])
        return protect

    def _gc_orphan_boards() -> None:
        app_store.gc_empty_boards(
            older_than_seconds=float(orphan_board_hours) * 3600.0,
            protect_ids=_protected_board_ids(),
        )

    def _ui_page() -> FileResponse:
        page = STATIC / "v2.html"
        if not page.is_file():
            raise HTTPException(404, "UI missing")
        return FileResponse(page)

    @app_instance.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "service": "stork"}

    @app_instance.post("/api/ideas")
    def submit_idea(
        body: IdeaIn,
        request: Request,
        session: dict[str, str] = Depends(_session),
    ) -> dict[str, Any]:
        """Email a site idea to Ilia via levkine.ca SMTP (mailto fallback if unset)."""
        _rate_limit(request, "idea")
        from_name = (body.from_name or "").strip() or session.get("display_name") or "Someone"
        board_id = session.get("board_id") or ""
        try:
            result = send_idea_email(
                idea=body.idea,
                from_name=from_name,
                board_id=board_id,
                board_url=_board_url(board_id) if board_id else "",
                env=env,
                smtp=smtp,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 — surface SMTP/network failures cleanly
            raise HTTPException(502, f"Could not send email: {exc}") from exc
        return {
            "ok": True,
            "sent": bool(result.get("sent")),
            "via": result.get("via"),
            "mailto": result.get("mailto"),
            "smtp_configured": smtp_configured(env=env),
        }

    @app_instance.get("/api/nicknames/suggest")
    def nicknames_suggest(spelling: str = "", session: dict[str, str] = Depends(_session)) -> dict[str, Any]:
        from stork.nicknames import format_nicknames, suggest_nicknames

        items = suggest_nicknames(spelling)
        return {"spelling": spelling.strip(), "nicknames": items, "text": format_nicknames(items)}

    @app_instance.get("/api/names/lookup")
    def names_lookup(spelling: str = "", session: dict[str, str] = Depends(_session)) -> dict[str, Any]:
        """Autofill hints: nicknames, origin/meaning when known, optional RU/HE written forms."""
        from stork.name_meta import lookup_name_meta

        return lookup_name_meta(spelling)

    @app_instance.get("/api/generator/meta")
    def generator_meta_endpoint(session: dict[str, str] = Depends(_session)) -> dict[str, Any]:
        return generator_meta()

    @app_instance.post("/api/generator/spin")
    def generator_spin_endpoint(
        body: GeneratorSpinIn,
        request: Request,
        session: dict[str, str] = Depends(_session),
    ) -> dict[str, Any]:
        _rate_limit(request, "generator")
        try:
            return generator_spin(
                body.mode,
                SpinFilters(
                    regions=body.regions or None,
                    length=body.length,
                    min_length=body.min_length,
                    max_length=body.max_length,
                    contains=body.contains or None,
                    starts_with=body.starts_with or None,
                    ends_with=body.ends_with or None,
                    gender=body.gender,
                ),
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app_instance.get("/api/meta")
    def meta() -> dict[str, Any]:
        return {
            "langs": list(LANGS),
            "max_columns": MAX_COLUMNS,
            "multi_board": True,
        }

    @app_instance.post("/api/boards")
    def create_board_public(body: BoardCreatePublic, request: Request) -> dict[str, Any]:
        """Start a new board — no password. Share the returned URL with family."""
        _rate_limit(request, "create_board")
        _gc_orphan_boards()
        board = app_store.create_board(body.title.strip() or "Name board")
        return _board_public(board)

    @app_instance.get("/api/boards/{board_id}")
    def get_board_public(board_id: str) -> dict[str, Any]:
        board = app_store.find_board(board_id)
        if not board:
            raise HTTPException(404, "Board not found")
        return _board_public(board)

    @app_instance.get("/api/resolve")
    def resolve_invite(invite: str = "") -> dict[str, Any]:
        """Map a legacy invite token to a board URL."""
        board = app_store.find_board_by_invite(invite)
        if not board:
            raise HTTPException(404, "Board not found")
        return _board_public(board)

    @app_instance.post("/api/session")
    def create_session(body: SessionIn, response: Response, request: Request) -> dict[str, Any]:
        _rate_limit(request, "session")
        board = _resolve_board(board_id=body.board_id, invite=body.invite)
        voter = secrets.token_urlsafe(16)
        display = body.display_name.strip()
        kwargs = _cookie_kwargs()
        response.set_cookie("stork_board", board["id"], **kwargs)
        response.set_cookie("stork_voter", voter, **kwargs)
        response.set_cookie("stork_name", display, **{**kwargs, "httponly": False})
        response.delete_cookie("stork_invite", path="/")
        return {
            "ok": True,
            "display_name": display,
            "board": _board_public(board),
        }

    @app_instance.get("/api/session")
    def get_session(
        stork_board: str | None = Cookie(default=None),
        stork_invite: str | None = Cookie(default=None),
        stork_voter: str | None = Cookie(default=None),
        stork_name: str | None = Cookie(default=None),
        x_stork_board: str | None = Header(default=None),
        x_stork_invite: str | None = Header(default=None),
    ) -> dict[str, Any]:
        board = None
        try:
            board = _resolve_board(
                board_id=x_stork_board or stork_board,
                invite=x_stork_invite or stork_invite,
            )
        except HTTPException:
            board = None
        authed = bool(board) and bool(stork_voter) and bool(stork_name)
        return {
            "authenticated": authed,
            "display_name": stork_name or "",
            "board": (_board_public(board) if board else None),
        }

    @app_instance.delete("/api/session")
    def clear_session(response: Response) -> dict[str, Any]:
        response.delete_cookie("stork_board", path="/")
        response.delete_cookie("stork_voter", path="/")
        response.delete_cookie("stork_name", path="/")
        response.delete_cookie("stork_invite", path="/")
        return {"ok": True}

    @app_instance.get("/api/columns")
    def list_columns(session: dict[str, str] = Depends(_session)) -> dict[str, Any]:
        return {"items": app_store.list_columns(session["board_id"]), "max": MAX_COLUMNS}

    @app_instance.post("/api/columns")
    def add_column(session: dict[str, str] = Depends(_session)) -> dict[str, Any]:
        _assert_writable(session["board_id"])
        try:
            return app_store.add_column(session["board_id"], "")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app_instance.patch("/api/columns/{column_id}")
    def rename_column(
        column_id: str,
        body: ColumnPatch,
        session: dict[str, str] = Depends(_session),
    ) -> dict[str, Any]:
        _assert_writable(session["board_id"])
        updated = app_store.rename_column(session["board_id"], column_id, body.label)
        if not updated:
            raise HTTPException(404, "Column not found")
        return updated

    @app_instance.delete("/api/columns/{column_id}")
    def delete_column(
        column_id: str,
        session: dict[str, str] = Depends(_session),
    ) -> dict[str, Any]:
        _assert_writable(session["board_id"])
        try:
            if not app_store.delete_column(session["board_id"], column_id):
                raise HTTPException(404, "Column not found")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True, "items": app_store.list_columns(session["board_id"])}

    @app_instance.get("/api/names")
    def list_names(kind: str = "c1", session: dict[str, str] = Depends(_session)) -> dict[str, Any]:
        try:
            return {"items": app_store.list_names(session["board_id"], kind, voter_key=session["voter_key"])}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app_instance.post("/api/names")
    def add_name(body: NameIn, session: dict[str, str] = Depends(_session)) -> dict[str, Any]:
        _assert_writable(session["board_id"])
        from stork.name_meta import apply_flat_overrides, merge_locales_with_meta

        locales = {k: v.model_dump() for k, v in body.locales.items()}
        locales = merge_locales_with_meta(body.spelling, locales)
        locales = apply_flat_overrides(
            locales,
            origin=body.origin,
            meaning=body.meaning,
            form_ru=body.form_ru,
            form_he=body.form_he,
        )
        try:
            return app_store.add_name(
                board_id=session["board_id"],
                kind=body.kind,
                spelling=body.spelling,
                created_by=session["display_name"],
                locales=locales,
                significance=body.significance,
                nicknames=body.nicknames,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app_instance.patch("/api/names/{name_id}")
    def patch_name(
        name_id: int,
        body: NamePatch,
        session: dict[str, str] = Depends(_session),
    ) -> dict[str, Any]:
        _assert_writable(session["board_id"])
        locales = {k: v.model_dump() for k, v in body.locales.items()} if body.locales else None
        if body.significance is None and body.nicknames is None and not locales:
            raise HTTPException(400, "nothing to update")
        updated = app_store.update_name(
            name_id,
            locales=locales,
            significance=body.significance,
            nicknames=body.nicknames,
            board_id=session["board_id"],
        )
        if not updated:
            raise HTTPException(404, "Name not found")
        return updated

    @app_instance.post("/api/names/{name_id}/move")
    def move_name(
        name_id: int,
        body: MoveIn,
        session: dict[str, str] = Depends(_session),
    ) -> dict[str, Any]:
        _assert_writable(session["board_id"])
        try:
            updated = app_store.move_name(name_id, body.kind, board_id=session["board_id"])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not updated:
            raise HTTPException(404, "Name not found")
        return updated

    @app_instance.post("/api/names/{name_id}/vote")
    def vote_name(
        name_id: int,
        body: VoteIn,
        request: Request,
        session: dict[str, str] = Depends(_session),
    ) -> dict[str, Any]:
        _assert_writable(session["board_id"])
        _rate_limit(request, "vote")
        try:
            updated = app_store.vote(
                name_id=name_id,
                voter_key=session["voter_key"],
                voter_name=session["display_name"],
                value=body.value,
                board_id=session["board_id"],
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not updated:
            raise HTTPException(404, "Name not found")
        return updated

    @app_instance.post("/api/names/{name_id}/recording/{lang}")
    async def upload_recording(
        name_id: int,
        lang: str,
        request: Request,
        session: dict[str, str] = Depends(_session),
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        _assert_writable(session["board_id"])
        _rate_limit(request, "upload")
        if lang not in LANGS:
            raise HTTPException(400, "lang must be en, ru, or he")
        raw = await file.read(max_upload_bytes + 1)
        if len(raw) > max_upload_bytes:
            raise HTTPException(413, f"recording too large (max {max_upload_bytes} bytes)")
        sniffed = sniff_audio(raw)
        if not sniffed:
            raise HTTPException(400, "unrecognized audio format")
        claimed = (file.content_type or sniffed).split(";")[0].strip().lower()
        if claimed not in ALLOWED_AUDIO and claimed != sniffed:
            raise HTTPException(400, f"unsupported audio type: {claimed}")
        content_type = sniffed
        ext = ext_for_content_type(content_type)
        try:
            updated = app_store.save_recording(
                name_id=name_id,
                lang=lang,
                data=raw,
                content_type=content_type,
                recorded_by=session["display_name"],
                ext=ext,
                board_id=session["board_id"],
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not updated:
            raise HTTPException(404, "Name not found")
        return updated

    @app_instance.get("/api/names/{name_id}/recording/{lang}")
    def get_recording(
        name_id: int,
        lang: str,
        session: dict[str, str] = Depends(_session),
    ) -> FileResponse:
        if lang not in LANGS:
            raise HTTPException(400, "lang must be en, ru, or he")
        found = app_store.get_recording(name_id, lang, board_id=session["board_id"])
        if not found:
            raise HTTPException(404, "Recording not found")
        path, content_type = found
        return FileResponse(path, media_type=content_type, filename=path.name)

    @app_instance.delete("/api/names/{name_id}/recording/{lang}")
    def delete_recording(
        name_id: int,
        lang: str,
        session: dict[str, str] = Depends(_session),
    ) -> dict[str, Any]:
        _assert_writable(session["board_id"])
        try:
            updated = app_store.delete_recording(name_id, lang, board_id=session["board_id"])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not updated:
            raise HTTPException(404, "Name not found")
        return updated

    @app_instance.delete("/api/names/{name_id}")
    def delete_name(name_id: int, _: None = Depends(_admin)) -> dict[str, Any]:
        if not app_store.delete_name(name_id):
            raise HTTPException(404, "Name not found")
        return {"ok": True}

    @app_instance.get("/api/admin/boards")
    def admin_list_boards(_: None = Depends(_admin)) -> dict[str, Any]:
        items = []
        for b in app_store.list_boards(include_invite=True):
            items.append(
                {
                    **_board_public(b),
                    "created_at": b["created_at"],
                }
            )
        return {"items": items}

    @app_instance.post("/api/admin/boards")
    def admin_create_board(body: BoardCreate, _: None = Depends(_admin)) -> dict[str, Any]:
        try:
            board = app_store.create_board(body.title, body.invite)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {**_board_public(board), "created_at": board["created_at"]}

    @app_instance.patch("/api/admin/boards/{board_id}")
    def admin_rename_board(
        board_id: str,
        body: BoardPatch,
        _: None = Depends(_admin),
    ) -> dict[str, Any]:
        try:
            updated = app_store.rename_board(board_id, body.title)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not updated:
            raise HTTPException(404, "Board not found")
        return {**_board_public(updated), "created_at": updated["created_at"]}

    @app_instance.delete("/api/admin/boards/{board_id}")
    def admin_delete_board(board_id: str, _: None = Depends(_admin)) -> dict[str, Any]:
        try:
            if not app_store.delete_board(board_id):
                raise HTTPException(404, "Board not found")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True}

    @app_instance.get("/")
    def home() -> FileResponse:
        return _ui_page()

    @app_instance.get("/b/{board_id}")
    def board_page(board_id: str) -> FileResponse:
        if not app_store.find_board(board_id):
            raise HTTPException(404, "Board not found")
        return _ui_page()

    @app_instance.get("/v1")
    def v1() -> RedirectResponse:
        return RedirectResponse(url="/", status_code=302)

    @app_instance.get("/v2")
    def v2() -> RedirectResponse:
        return RedirectResponse(url="/", status_code=302)

    return app_instance


_default_app: FastAPI | None = None


def _get_default_app() -> FastAPI:
    global _default_app
    if _default_app is None:
        _default_app = create_app()
    return _default_app


def __getattr__(name: str) -> Any:
    if name == "app":
        return _get_default_app()
    if name == "store":
        return _get_default_app().state.store
    if name == "limiter":
        return _get_default_app().state.limiter
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
