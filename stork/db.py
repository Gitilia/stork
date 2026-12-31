"""SQLite persistence: boards, columns, names, locales, votes, recordings."""

from __future__ import annotations

import json
import secrets
import sqlite3
import threading
from pathlib import Path
from typing import Any

from stork.effects import DEFAULT_CLOCK, Clock

LANGS = ("en", "ru", "he")
MAX_COLUMNS = 4
LEGACY_KIND_ORDER = ("first", "middle", "hebrew", "russian")
LEGACY_LABELS = {
    "first": "First",
    "middle": "Middle",
    "hebrew": "Hebrew",
    "russian": "Russian",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS boards (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  invite_token TEXT NOT NULL UNIQUE,
  created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS board_columns (
  board_id TEXT NOT NULL REFERENCES boards(id) ON DELETE CASCADE,
  id TEXT NOT NULL,
  label TEXT NOT NULL DEFAULT '',
  position INTEGER NOT NULL,
  created_at REAL NOT NULL,
  PRIMARY KEY (board_id, id),
  UNIQUE (board_id, position)
);

CREATE TABLE IF NOT EXISTS names (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  board_id TEXT NOT NULL REFERENCES boards(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  spelling TEXT NOT NULL,
  created_by TEXT NOT NULL DEFAULT '',
  significance TEXT NOT NULL DEFAULT '',
  nicknames TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL,
  UNIQUE (board_id, kind, spelling COLLATE NOCASE)
);

CREATE TABLE IF NOT EXISTS locales (
  name_id INTEGER NOT NULL REFERENCES names(id) ON DELETE CASCADE,
  lang TEXT NOT NULL CHECK (lang IN ('en', 'ru', 'he')),
  pronunciation TEXT NOT NULL DEFAULT '',
  origin TEXT NOT NULL DEFAULT '',
  meaning TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (name_id, lang)
);

CREATE TABLE IF NOT EXISTS votes (
  name_id INTEGER NOT NULL REFERENCES names(id) ON DELETE CASCADE,
  voter_key TEXT NOT NULL,
  voter_name TEXT NOT NULL DEFAULT '',
  value INTEGER NOT NULL CHECK (value IN (-1, 1)),
  created_at REAL NOT NULL,
  PRIMARY KEY (name_id, voter_key)
);

CREATE TABLE IF NOT EXISTS recordings (
  name_id INTEGER NOT NULL REFERENCES names(id) ON DELETE CASCADE,
  lang TEXT NOT NULL CHECK (lang IN ('en', 'ru', 'he')),
  path TEXT NOT NULL,
  content_type TEXT NOT NULL DEFAULT 'audio/webm',
  recorded_by TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL,
  PRIMARY KEY (name_id, lang)
);

CREATE INDEX IF NOT EXISTS idx_names_board_kind ON names(board_id, kind);
CREATE INDEX IF NOT EXISTS idx_votes_name ON votes(name_id);
"""


class Store:
    def __init__(
        self,
        path: Path,
        bootstrap_invite: str = "",
        bootstrap_title: str = "Family",
        *,
        clock: Clock = DEFAULT_CLOCK,
    ) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.audio_dir = self.path.parent / "recordings"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        with self._lock:
            # Boards table first so invite bootstrap / attach can run before indexes.
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS boards (
                  id TEXT PRIMARY KEY,
                  title TEXT NOT NULL,
                  invite_token TEXT NOT NULL UNIQUE,
                  created_at REAL NOT NULL
                )
                """
            )
            self._migrate_legacy_pre_boards()
            self._migrate_attach_boards(bootstrap_invite.strip(), bootstrap_title.strip() or "Family")
            self._conn.executescript(_SCHEMA)
            self._migrate_significance_column()
            self._migrate_nicknames_column()
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _table_sql(self, name: str) -> str:
        row = self._conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
            (name,),
        ).fetchone()
        return (row["sql"] or "") if row else ""

    def _table_exists(self, name: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (name,),
        ).fetchone()
        return row is not None

    def _migrate_legacy_pre_boards(self) -> None:
        """Normalize pre-board schemas so the boards migration can attach cleanly."""
        if not self._table_exists("names"):
            return
        sql = self._table_sql("names")
        if "board_id" in sql:
            return
        # Drop kind CHECK if present
        if "CHECK" in sql.upper():
            self._conn.executescript(
                """
                CREATE TABLE names_legacy (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  kind TEXT NOT NULL,
                  spelling TEXT NOT NULL,
                  created_by TEXT NOT NULL DEFAULT '',
                  created_at REAL NOT NULL,
                  UNIQUE (kind, spelling COLLATE NOCASE)
                );
                INSERT INTO names_legacy (id, kind, spelling, created_by, created_at)
                  SELECT id, kind, spelling, created_by, created_at FROM names;
                DROP TABLE names;
                ALTER TABLE names_legacy RENAME TO names;
                """
            )
        # Ensure board_columns exists in old shape for later rewrite
        if not self._table_exists("board_columns"):
            self._conn.execute(
                """
                CREATE TABLE board_columns (
                  id TEXT PRIMARY KEY,
                  label TEXT NOT NULL DEFAULT '',
                  position INTEGER NOT NULL UNIQUE,
                  created_at REAL NOT NULL
                )
                """
            )
            used = [r["kind"] for r in self._conn.execute("SELECT DISTINCT kind FROM names").fetchall()]
            ordered: list[str] = []
            for legacy in LEGACY_KIND_ORDER:
                if legacy in used:
                    ordered.append(legacy)
            for kind in used:
                if kind not in ordered:
                    ordered.append(kind)
            if not ordered:
                ordered = ["c1"]
            for i, old in enumerate(ordered[:MAX_COLUMNS]):
                new_id = old if old.startswith("c") and old[1:].isdigit() else f"c{i + 1}"
                label = LEGACY_LABELS.get(old, "First" if i == 0 else "")
                self._conn.execute(
                    "INSERT INTO board_columns (id, label, position, created_at) VALUES (?, ?, ?, ?)",
                    (new_id, label, i, self._clock.now()),
                )
                if old != new_id:
                    self._conn.execute("UPDATE names SET kind = ? WHERE kind = ?", (new_id, old))

    def _migrate_attach_boards(self, bootstrap_invite: str, bootstrap_title: str) -> None:
        names_sql = self._table_sql("names")
        cols_sql = self._table_sql("board_columns")
        needs_names = self._table_exists("names") and "board_id" not in names_sql
        needs_cols = self._table_exists("board_columns") and "board_id" not in cols_sql

        if not needs_names and not needs_cols:
            # Ensure board_columns exists before seeding a first column.
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS board_columns (
                  board_id TEXT NOT NULL,
                  id TEXT NOT NULL,
                  label TEXT NOT NULL DEFAULT '',
                  position INTEGER NOT NULL,
                  created_at REAL NOT NULL,
                  PRIMARY KEY (board_id, id),
                  UNIQUE (board_id, position)
                )
                """
            )
            # Ensure at least one board when invite configured
            if bootstrap_invite and not self._conn.execute("SELECT 1 FROM boards LIMIT 1").fetchone():
                self._create_board_unlocked(bootstrap_title, bootstrap_invite)
                board_id = self._conn.execute(
                    "SELECT id FROM boards WHERE invite_token = ?", (bootstrap_invite,)
                ).fetchone()["id"]
                self._conn.execute(
                    "INSERT INTO board_columns (board_id, id, label, position, created_at) VALUES (?, 'c1', 'First', 0, ?)",
                    (board_id, self._clock.now()),
                )
            elif bootstrap_invite:
                # Keep env invite mapped to a board (create if missing)
                found = self._conn.execute(
                    "SELECT id FROM boards WHERE invite_token = ?", (bootstrap_invite,)
                ).fetchone()
                if not found:
                    # Prefer updating the oldest board's invite only if unique
                    oldest = self._conn.execute("SELECT id FROM boards ORDER BY created_at ASC LIMIT 1").fetchone()
                    if oldest and self._conn.execute("SELECT COUNT(*) AS n FROM boards").fetchone()["n"] == 1:
                        self._conn.execute(
                            "UPDATE boards SET invite_token = ? WHERE id = ?",
                            (bootstrap_invite, oldest["id"]),
                        )
                    else:
                        self._create_board_unlocked(bootstrap_title, bootstrap_invite)
                        board_id = self._conn.execute(
                            "SELECT id FROM boards WHERE invite_token = ?", (bootstrap_invite,)
                        ).fetchone()["id"]
                        if not self._conn.execute(
                            "SELECT 1 FROM board_columns WHERE board_id = ?", (board_id,)
                        ).fetchone():
                            self._conn.execute(
                                "INSERT INTO board_columns (board_id, id, label, position, created_at) VALUES (?, 'c1', 'First', 0, ?)",
                                (board_id, self._clock.now()),
                            )
            return

        invite = bootstrap_invite or secrets.token_urlsafe(18)
        board_id = "b_" + secrets.token_urlsafe(8)
        self._conn.execute(
            "INSERT OR IGNORE INTO boards (id, title, invite_token, created_at) VALUES (?, ?, ?, ?)",
            (board_id, bootstrap_title, invite, self._clock.now()),
        )
        # If ignore hit (token clash), fetch existing
        row = self._conn.execute("SELECT id FROM boards WHERE invite_token = ?", (invite,)).fetchone()
        board_id = row["id"]

        if needs_cols:
            self._conn.executescript(
                f"""
                CREATE TABLE board_columns_new (
                  board_id TEXT NOT NULL,
                  id TEXT NOT NULL,
                  label TEXT NOT NULL DEFAULT '',
                  position INTEGER NOT NULL,
                  created_at REAL NOT NULL,
                  PRIMARY KEY (board_id, id),
                  UNIQUE (board_id, position)
                );
                INSERT INTO board_columns_new (board_id, id, label, position, created_at)
                  SELECT '{board_id}', id, label, position, created_at FROM board_columns;
                DROP TABLE board_columns;
                ALTER TABLE board_columns_new RENAME TO board_columns;
                """
            )
        if needs_names:
            self._conn.executescript(
                f"""
                CREATE TABLE names_new (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  board_id TEXT NOT NULL,
                  kind TEXT NOT NULL,
                  spelling TEXT NOT NULL,
                  created_by TEXT NOT NULL DEFAULT '',
                  created_at REAL NOT NULL,
                  UNIQUE (board_id, kind, spelling COLLATE NOCASE)
                );
                INSERT INTO names_new (id, board_id, kind, spelling, created_by, created_at)
                  SELECT id, '{board_id}', kind, spelling, created_by, created_at FROM names;
                DROP TABLE names;
                ALTER TABLE names_new RENAME TO names;
                CREATE INDEX IF NOT EXISTS idx_names_board_kind ON names(board_id, kind);
                """
            )
        if not self._conn.execute("SELECT 1 FROM board_columns WHERE board_id = ?", (board_id,)).fetchone():
            self._conn.execute(
                "INSERT INTO board_columns (board_id, id, label, position, created_at) VALUES (?, 'c1', 'First', 0, ?)",
                (board_id, self._clock.now()),
            )

    def _migrate_significance_column(self) -> None:
        """Add personal significance note on names (why this name matters to the family)."""
        if not self._table_exists("names"):
            return
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info(names)").fetchall()}
        if "significance" not in cols:
            self._conn.execute("ALTER TABLE names ADD COLUMN significance TEXT NOT NULL DEFAULT ''")

    def _migrate_nicknames_column(self) -> None:
        """Add nickname ideas; backfill curated suggestions once when the column is added."""
        from stork.nicknames import nicknames_for_new_name

        if not self._table_exists("names"):
            return
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info(names)").fetchall()}
        if "nicknames" in cols:
            return
        self._conn.execute("ALTER TABLE names ADD COLUMN nicknames TEXT NOT NULL DEFAULT ''")
        rows = self._conn.execute("SELECT id, spelling FROM names").fetchall()
        for row in rows:
            suggested = nicknames_for_new_name(row["spelling"], "")
            if not suggested:
                continue
            self._conn.execute("UPDATE names SET nicknames = ? WHERE id = ?", (suggested, row["id"]))

    def _create_board_unlocked(self, title: str, invite_token: str) -> dict[str, Any]:
        board_id = "b_" + secrets.token_urlsafe(8)
        now = self._clock.now()
        self._conn.execute(
            "INSERT INTO boards (id, title, invite_token, created_at) VALUES (?, ?, ?, ?)",
            (board_id, title[:80], invite_token, now),
        )
        return {"id": board_id, "title": title[:80], "invite_token": invite_token, "created_at": now}

    def _board_row(self, row: sqlite3.Row, *, include_invite: bool = False) -> dict[str, Any]:
        out = {
            "id": row["id"],
            "title": row["title"],
            "created_at": row["created_at"],
        }
        if include_invite:
            out["invite_token"] = row["invite_token"]
        return out

    def find_board_by_invite(self, invite: str) -> dict[str, Any] | None:
        invite = (invite or "").strip()
        if not invite:
            return None
        with self._lock:
            row = self._conn.execute("SELECT * FROM boards WHERE invite_token = ?", (invite,)).fetchone()
            return self._board_row(row) if row else None

    def find_board(self, board_id: str) -> dict[str, Any] | None:
        board_id = (board_id or "").strip()
        if not board_id:
            return None
        with self._lock:
            row = self._conn.execute("SELECT * FROM boards WHERE id = ?", (board_id,)).fetchone()
            return self._board_row(row) if row else None

    def get_board(self, board_id: str) -> dict[str, Any] | None:
        return self.find_board(board_id)

    def list_boards(self, *, include_invite: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM boards ORDER BY created_at").fetchall()
            return [self._board_row(r, include_invite=include_invite) for r in rows]

    def create_board(self, title: str, invite_token: str | None = None) -> dict[str, Any]:
        title = (title or "").strip()[:80] or "Family"
        token = (invite_token or "").strip() or secrets.token_urlsafe(18)
        with self._lock:
            if self._conn.execute("SELECT 1 FROM boards WHERE invite_token = ?", (token,)).fetchone():
                raise ValueError("invite token already in use")
            board = self._create_board_unlocked(title, token)
            self._conn.execute(
                "INSERT INTO board_columns (board_id, id, label, position, created_at) VALUES (?, 'c1', 'First', 0, ?)",
                (board["id"], self._clock.now()),
            )
            self._conn.commit()
            return {**board, "invite_token": token}

    def rename_board(self, board_id: str, title: str) -> dict[str, Any] | None:
        title = (title or "").strip()[:80]
        if not title:
            raise ValueError("title required")
        with self._lock:
            cur = self._conn.execute("UPDATE boards SET title = ? WHERE id = ?", (title, board_id))
            if cur.rowcount == 0:
                return None
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM boards WHERE id = ?", (board_id,)).fetchone()
            assert row is not None
            return self._board_row(row, include_invite=True)

    def delete_board(self, board_id: str) -> bool:
        with self._lock:
            return self._delete_board_unlocked(board_id)

    def _delete_board_unlocked(self, board_id: str) -> bool:
        count = self._conn.execute("SELECT COUNT(*) AS n FROM boards").fetchone()["n"]
        if count <= 1:
            raise ValueError("keep at least one board")
        name_ids = [
            r["id"] for r in self._conn.execute("SELECT id FROM names WHERE board_id = ?", (board_id,)).fetchall()
        ]
        for name_id in name_ids:
            recs = self._conn.execute("SELECT path FROM recordings WHERE name_id = ?", (name_id,)).fetchall()
            for rec in recs:
                path = self.audio_dir / rec["path"]
                if path.is_file():
                    path.unlink()
        cur = self._conn.execute("DELETE FROM boards WHERE id = ?", (board_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def gc_empty_boards(
        self,
        *,
        older_than_seconds: float,
        protect_ids: set[str] | None = None,
    ) -> list[str]:
        """Delete boards with no names older than the cutoff (except protected ids)."""
        protect = set(protect_ids or ())
        cutoff = self._clock.now() - max(0.0, older_than_seconds)
        deleted: list[str] = []
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT b.id FROM boards b
                WHERE b.created_at < ?
                  AND NOT EXISTS (SELECT 1 FROM names n WHERE n.board_id = b.id)
                ORDER BY b.created_at ASC
                """,
                (cutoff,),
            ).fetchall()
            for row in rows:
                board_id = row["id"]
                if board_id in protect:
                    continue
                remaining = self._conn.execute("SELECT COUNT(*) AS n FROM boards").fetchone()["n"]
                if remaining <= 1:
                    break
                try:
                    if self._delete_board_unlocked(board_id):
                        deleted.append(board_id)
                except ValueError:
                    break
        return deleted

    def _column_ids(self, board_id: str) -> set[str]:
        rows = self._conn.execute("SELECT id FROM board_columns WHERE board_id = ?", (board_id,)).fetchall()
        return {r["id"] for r in rows}

    def _column_row(self, board_id: str, row: sqlite3.Row) -> dict[str, Any]:
        count = self._conn.execute(
            "SELECT COUNT(*) AS n FROM names WHERE board_id = ? AND kind = ?",
            (board_id, row["id"]),
        ).fetchone()["n"]
        return {
            "id": row["id"],
            "label": row["label"],
            "position": row["position"],
            "created_at": row["created_at"],
            "name_count": int(count),
        }

    def list_columns(self, board_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM board_columns WHERE board_id = ? ORDER BY position",
                (board_id,),
            ).fetchall()
            return [self._column_row(board_id, r) for r in rows]

    def add_column(self, board_id: str, label: str = "") -> dict[str, Any]:
        label = (label or "").strip()[:40]
        with self._lock:
            if not self._conn.execute("SELECT 1 FROM boards WHERE id = ?", (board_id,)).fetchone():
                raise ValueError("unknown board")
            rows = self._conn.execute(
                "SELECT id, position FROM board_columns WHERE board_id = ? ORDER BY position",
                (board_id,),
            ).fetchall()
            if len(rows) >= MAX_COLUMNS:
                raise ValueError(f"at most {MAX_COLUMNS} columns")
            used = {r["id"] for r in rows}
            new_id = next(f"c{i}" for i in range(1, MAX_COLUMNS + 1) if f"c{i}" not in used)
            position = max((r["position"] for r in rows), default=-1) + 1
            self._conn.execute(
                "INSERT INTO board_columns (board_id, id, label, position, created_at) VALUES (?, ?, ?, ?, ?)",
                (board_id, new_id, label, position, self._clock.now()),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM board_columns WHERE board_id = ? AND id = ?",
                (board_id, new_id),
            ).fetchone()
            assert row is not None
            return self._column_row(board_id, row)

    def rename_column(self, board_id: str, column_id: str, label: str) -> dict[str, Any] | None:
        label = (label or "").strip()[:40]
        with self._lock:
            cur = self._conn.execute(
                "UPDATE board_columns SET label = ? WHERE board_id = ? AND id = ?",
                (label, board_id, column_id),
            )
            if cur.rowcount == 0:
                return None
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM board_columns WHERE board_id = ? AND id = ?",
                (board_id, column_id),
            ).fetchone()
            assert row is not None
            return self._column_row(board_id, row)

    def delete_column(self, board_id: str, column_id: str) -> bool:
        with self._lock:
            count = self._conn.execute(
                "SELECT COUNT(*) AS n FROM board_columns WHERE board_id = ?",
                (board_id,),
            ).fetchone()["n"]
            if count <= 1:
                raise ValueError("keep at least one column")
            first = self._conn.execute(
                "SELECT id FROM board_columns WHERE board_id = ? ORDER BY position ASC LIMIT 1",
                (board_id,),
            ).fetchone()
            if first and first["id"] == column_id:
                raise ValueError("cannot remove the first column")
            row = self._conn.execute(
                "SELECT id FROM board_columns WHERE board_id = ? AND id = ?",
                (board_id, column_id),
            ).fetchone()
            if not row:
                return False
            name_ids = [
                r["id"]
                for r in self._conn.execute(
                    "SELECT id FROM names WHERE board_id = ? AND kind = ?",
                    (board_id, column_id),
                ).fetchall()
            ]
            for name_id in name_ids:
                recs = self._conn.execute("SELECT path FROM recordings WHERE name_id = ?", (name_id,)).fetchall()
                for rec in recs:
                    path = self.audio_dir / rec["path"]
                    if path.is_file():
                        path.unlink()
            self._conn.execute(
                "DELETE FROM names WHERE board_id = ? AND kind = ?",
                (board_id, column_id),
            )
            self._conn.execute(
                "DELETE FROM board_columns WHERE board_id = ? AND id = ?",
                (board_id, column_id),
            )
            remaining = self._conn.execute(
                "SELECT id FROM board_columns WHERE board_id = ? ORDER BY position",
                (board_id,),
            ).fetchall()
            for i, rem in enumerate(remaining):
                self._conn.execute(
                    "UPDATE board_columns SET position = ? WHERE board_id = ? AND id = ?",
                    (i, board_id, rem["id"]),
                )
            self._conn.commit()
            return True

    def _empty_locales(self) -> dict[str, dict[str, str]]:
        return {lang: {"pronunciation": "", "origin": "", "meaning": ""} for lang in LANGS}

    def _empty_recordings(self) -> dict[str, bool]:
        return {lang: False for lang in LANGS}

    def _normalize_locales(self, locales: dict[str, Any] | None) -> dict[str, dict[str, str]]:
        out = self._empty_locales()
        if not locales:
            return out
        for lang in LANGS:
            raw = locales.get(lang) or {}
            if not isinstance(raw, dict):
                continue
            out[lang] = {
                "pronunciation": str(raw.get("pronunciation") or "").strip()[:200],
                "origin": str(raw.get("origin") or "").strip()[:200],
                "meaning": str(raw.get("meaning") or "").strip()[:500],
            }
        return out

    def _recordings_flags(self, name_id: int) -> dict[str, bool]:
        flags = self._empty_recordings()
        for row in self._conn.execute("SELECT lang FROM recordings WHERE name_id = ?", (name_id,)).fetchall():
            flags[row["lang"]] = True
        return flags

    def _row_to_name(self, row: sqlite3.Row, score: int, vote_count: int, my_vote: int | None) -> dict[str, Any]:
        locales = self._empty_locales()
        for loc in self._conn.execute(
            "SELECT lang, pronunciation, origin, meaning FROM locales WHERE name_id = ?",
            (row["id"],),
        ).fetchall():
            locales[loc["lang"]] = {
                "pronunciation": loc["pronunciation"],
                "origin": loc["origin"],
                "meaning": loc["meaning"],
            }
        return {
            "id": row["id"],
            "board_id": row["board_id"],
            "kind": row["kind"],
            "spelling": row["spelling"],
            "created_by": row["created_by"],
            "significance": (row["significance"] if "significance" in row.keys() else "") or "",
            "nicknames": self._nicknames_out(
                row["spelling"],
                (row["nicknames"] if "nicknames" in row.keys() else "") or "",
            ),
            "created_at": row["created_at"],
            "locales": locales,
            "recordings": self._recordings_flags(row["id"]),
            "score": score,
            "vote_count": vote_count,
            "my_vote": my_vote,
        }

    def _nicknames_out(self, spelling: str, raw: str) -> str:
        from stork.nicknames import nicknames_excluding_spelling

        return nicknames_excluding_spelling(spelling, raw)

    def list_names(self, board_id: str, kind: str, voter_key: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if kind not in self._column_ids(board_id):
                raise ValueError("unknown column")
            rows = self._conn.execute(
                "SELECT * FROM names WHERE board_id = ? AND kind = ? ORDER BY spelling COLLATE NOCASE",
                (board_id, kind),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                score_row = self._conn.execute(
                    "SELECT COALESCE(SUM(value), 0) AS score, COUNT(*) AS vote_count FROM votes WHERE name_id = ?",
                    (row["id"],),
                ).fetchone()
                my_vote = None
                if voter_key:
                    vote = self._conn.execute(
                        "SELECT value FROM votes WHERE name_id = ? AND voter_key = ?",
                        (row["id"], voter_key),
                    ).fetchone()
                    if vote:
                        my_vote = int(vote["value"])
                out.append(
                    self._row_to_name(
                        row,
                        int(score_row["score"]),
                        int(score_row["vote_count"]),
                        my_vote,
                    )
                )
            out.sort(key=lambda n: (-n["score"], n["spelling"].casefold()))
            return out

    def get_name(
        self,
        name_id: int,
        voter_key: str | None = None,
        board_id: str | None = None,
    ) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM names WHERE id = ?", (name_id,)).fetchone()
            if not row:
                return None
            if board_id is not None and row["board_id"] != board_id:
                return None
            score_row = self._conn.execute(
                "SELECT COALESCE(SUM(value), 0) AS score, COUNT(*) AS vote_count FROM votes WHERE name_id = ?",
                (name_id,),
            ).fetchone()
            my_vote = None
            if voter_key:
                vote = self._conn.execute(
                    "SELECT value FROM votes WHERE name_id = ? AND voter_key = ?",
                    (name_id, voter_key),
                ).fetchone()
                if vote:
                    my_vote = int(vote["value"])
            return self._row_to_name(
                row,
                int(score_row["score"]),
                int(score_row["vote_count"]),
                my_vote,
            )

    def add_name(
        self,
        board_id: str,
        kind: str,
        spelling: str,
        created_by: str,
        locales: dict[str, Any] | None = None,
        significance: str = "",
        nicknames: str = "",
    ) -> dict[str, Any]:
        from stork.nicknames import nicknames_for_new_name

        spelling = spelling.strip()
        if not spelling or len(spelling) > 80:
            raise ValueError("spelling required (1–80 chars)")
        created_by = (created_by or "").strip()[:80]
        significance = (significance or "").strip()[:500]
        nicknames = nicknames_for_new_name(spelling, nicknames)
        locs = self._normalize_locales(locales)
        now = self._clock.now()
        with self._lock:
            if kind not in self._column_ids(board_id):
                raise ValueError("unknown column")
            try:
                cur = self._conn.execute(
                    """
                    INSERT INTO names (board_id, kind, spelling, created_by, significance, nicknames, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (board_id, kind, spelling, created_by, significance, nicknames, now),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("name already exists for this column") from exc
            name_id = int(cur.lastrowid)
            for lang, payload in locs.items():
                self._conn.execute(
                    "INSERT INTO locales (name_id, lang, pronunciation, origin, meaning) VALUES (?, ?, ?, ?, ?)",
                    (name_id, lang, payload["pronunciation"], payload["origin"], payload["meaning"]),
                )
            self._conn.commit()
        result = self.get_name(name_id, board_id=board_id)
        assert result is not None
        return result

    def move_name(
        self,
        name_id: int,
        new_kind: str,
        board_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Move a name to another column on the same board (votes/locales/recordings stay)."""
        new_kind = (new_kind or "").strip()
        with self._lock:
            row = self._conn.execute(
                "SELECT id, board_id, kind, spelling FROM names WHERE id = ?",
                (name_id,),
            ).fetchone()
            if not row or (board_id is not None and row["board_id"] != board_id):
                return None
            bid = row["board_id"]
            if new_kind not in self._column_ids(bid):
                raise ValueError("unknown column")
            if row["kind"] != new_kind:
                try:
                    self._conn.execute(
                        "UPDATE names SET kind = ? WHERE id = ?",
                        (new_kind, name_id),
                    )
                    self._conn.commit()
                except sqlite3.IntegrityError as exc:
                    raise ValueError("name already exists in that column") from exc
        return self.get_name(name_id, board_id=bid)

    def update_name(
        self,
        name_id: int,
        *,
        locales: dict[str, Any] | None = None,
        significance: str | None = None,
        nicknames: str | None = None,
        board_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Patch locales, significance, and/or nicknames for a name."""
        from stork.nicknames import nicknames_excluding_spelling

        if significance is None and nicknames is None and not locales:
            return self.get_name(name_id, board_id=board_id)
        patch: dict[str, dict[str, str]] = {}
        if locales:
            for lang, raw in locales.items():
                if lang not in LANGS or not isinstance(raw, dict):
                    continue
                patch[lang] = {
                    "pronunciation": str(raw.get("pronunciation") or "").strip()[:200],
                    "origin": str(raw.get("origin") or "").strip()[:200],
                    "meaning": str(raw.get("meaning") or "").strip()[:500],
                }
        with self._lock:
            row = self._conn.execute(
                "SELECT id, board_id, spelling FROM names WHERE id = ?",
                (name_id,),
            ).fetchone()
            if not row or (board_id is not None and row["board_id"] != board_id):
                return None
            if significance is not None:
                self._conn.execute(
                    "UPDATE names SET significance = ? WHERE id = ?",
                    ((significance or "").strip()[:500], name_id),
                )
            if nicknames is not None:
                self._conn.execute(
                    "UPDATE names SET nicknames = ? WHERE id = ?",
                    (nicknames_excluding_spelling(row["spelling"], nicknames), name_id),
                )
            for lang, payload in patch.items():
                self._conn.execute(
                    """
                    INSERT INTO locales (name_id, lang, pronunciation, origin, meaning)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(name_id, lang) DO UPDATE SET
                      pronunciation = excluded.pronunciation,
                      origin = excluded.origin,
                      meaning = excluded.meaning
                    """,
                    (name_id, lang, payload["pronunciation"], payload["origin"], payload["meaning"]),
                )
            self._conn.commit()
        return self.get_name(name_id, board_id=board_id)

    def update_locales(
        self,
        name_id: int,
        locales: dict[str, Any],
        board_id: str | None = None,
    ) -> dict[str, Any] | None:
        return self.update_name(name_id, locales=locales, board_id=board_id)

    def vote(
        self,
        name_id: int,
        voter_key: str,
        voter_name: str,
        value: int,
        board_id: str | None = None,
    ) -> dict[str, Any] | None:
        if value not in (-1, 0, 1):
            raise ValueError("vote must be -1, 0, or 1")
        voter_key = voter_key.strip()
        if not voter_key or len(voter_key) > 64:
            raise ValueError("invalid voter")
        voter_name = (voter_name or "").strip()[:80]
        with self._lock:
            row = self._conn.execute("SELECT id, board_id FROM names WHERE id = ?", (name_id,)).fetchone()
            if not row or (board_id is not None and row["board_id"] != board_id):
                return None
            if value == 0:
                self._conn.execute(
                    "DELETE FROM votes WHERE name_id = ? AND voter_key = ?",
                    (name_id, voter_key),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO votes (name_id, voter_key, voter_name, value, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(name_id, voter_key) DO UPDATE SET
                      value = excluded.value,
                      voter_name = excluded.voter_name,
                      created_at = excluded.created_at
                    """,
                    (name_id, voter_key, voter_name, value, self._clock.now()),
                )
            self._conn.commit()
        return self.get_name(name_id, voter_key=voter_key, board_id=board_id)

    def save_recording(
        self,
        name_id: int,
        lang: str,
        data: bytes,
        content_type: str,
        recorded_by: str,
        ext: str = "webm",
        board_id: str | None = None,
    ) -> dict[str, Any] | None:
        if lang not in LANGS:
            raise ValueError("invalid lang")
        if not data:
            raise ValueError("empty recording")
        if len(data) > 2_500_000:
            raise ValueError("recording too large (max ~2.5MB)")
        recorded_by = (recorded_by or "").strip()[:80]
        content_type = (content_type or "audio/webm").split(";")[0].strip()[:80]
        with self._lock:
            row = self._conn.execute("SELECT id, board_id FROM names WHERE id = ?", (name_id,)).fetchone()
            if not row or (board_id is not None and row["board_id"] != board_id):
                return None
            old = self._conn.execute(
                "SELECT path FROM recordings WHERE name_id = ? AND lang = ?",
                (name_id, lang),
            ).fetchone()
            rel = f"{name_id}-{lang}.{ext}"
            dest = self.audio_dir / rel
            dest.write_bytes(data)
            if old and old["path"] != rel:
                prev = self.audio_dir / old["path"]
                if prev.is_file():
                    prev.unlink()
            self._conn.execute(
                """
                INSERT INTO recordings (name_id, lang, path, content_type, recorded_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(name_id, lang) DO UPDATE SET
                  path = excluded.path,
                  content_type = excluded.content_type,
                  recorded_by = excluded.recorded_by,
                  created_at = excluded.created_at
                """,
                (name_id, lang, rel, content_type, recorded_by, self._clock.now()),
            )
            self._conn.commit()
        return self.get_name(name_id, board_id=board_id)

    def get_recording(
        self,
        name_id: int,
        lang: str,
        board_id: str | None = None,
    ) -> tuple[Path, str] | None:
        if lang not in LANGS:
            return None
        with self._lock:
            row = self._conn.execute("SELECT id, board_id FROM names WHERE id = ?", (name_id,)).fetchone()
            if not row or (board_id is not None and row["board_id"] != board_id):
                return None
            rec = self._conn.execute(
                "SELECT path, content_type FROM recordings WHERE name_id = ? AND lang = ?",
                (name_id, lang),
            ).fetchone()
            if not rec:
                return None
            path = (self.audio_dir / rec["path"]).resolve()
            try:
                path.relative_to(self.audio_dir.resolve())
            except ValueError:
                return None
            if not path.is_file():
                return None
            return path, rec["content_type"]

    def delete_recording(
        self,
        name_id: int,
        lang: str,
        board_id: str | None = None,
    ) -> dict[str, Any] | None:
        if lang not in LANGS:
            raise ValueError("invalid lang")
        with self._lock:
            row = self._conn.execute("SELECT id, board_id FROM names WHERE id = ?", (name_id,)).fetchone()
            if not row or (board_id is not None and row["board_id"] != board_id):
                return None
            rec = self._conn.execute(
                "SELECT path FROM recordings WHERE name_id = ? AND lang = ?",
                (name_id, lang),
            ).fetchone()
            if rec:
                path = self.audio_dir / rec["path"]
                if path.is_file():
                    path.unlink()
                self._conn.execute(
                    "DELETE FROM recordings WHERE name_id = ? AND lang = ?",
                    (name_id, lang),
                )
                self._conn.commit()
        return self.get_name(name_id, board_id=board_id)

    def delete_name(self, name_id: int) -> bool:
        with self._lock:
            recs = self._conn.execute("SELECT path FROM recordings WHERE name_id = ?", (name_id,)).fetchall()
            for rec in recs:
                path = self.audio_dir / rec["path"]
                if path.is_file():
                    path.unlink()
            cur = self._conn.execute("DELETE FROM names WHERE id = ?", (name_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def export_snapshot(self) -> str:
        with self._lock:
            names = [dict(r) for r in self._conn.execute("SELECT * FROM names").fetchall()]
            return json.dumps(names)
