"""SQLite persistence for names, locales, and votes."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

LANGS = ("en", "ru", "he")
KINDS = ("first", "middle")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS names (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK (kind IN ('first', 'middle')),
  spelling TEXT NOT NULL,
  created_by TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL,
  UNIQUE (kind, spelling COLLATE NOCASE)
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

CREATE INDEX IF NOT EXISTS idx_names_kind ON names(kind);
CREATE INDEX IF NOT EXISTS idx_votes_name ON votes(name_id);
"""


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _empty_locales(self) -> dict[str, dict[str, str]]:
        return {lang: {"pronunciation": "", "origin": "", "meaning": ""} for lang in LANGS}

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

    def _row_to_name(self, row: sqlite3.Row, score: int, vote_count: int, my_vote: int | None) -> dict[str, Any]:
        locales = self._empty_locales()
        cur = self._conn.execute(
            "SELECT lang, pronunciation, origin, meaning FROM locales WHERE name_id = ?",
            (row["id"],),
        )
        for loc in cur.fetchall():
            locales[loc["lang"]] = {
                "pronunciation": loc["pronunciation"],
                "origin": loc["origin"],
                "meaning": loc["meaning"],
            }
        return {
            "id": row["id"],
            "kind": row["kind"],
            "spelling": row["spelling"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "locales": locales,
            "score": score,
            "vote_count": vote_count,
            "my_vote": my_vote,
        }

    def list_names(self, kind: str, voter_key: str | None = None) -> list[dict[str, Any]]:
        if kind not in KINDS:
            raise ValueError("invalid kind")
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM names WHERE kind = ? ORDER BY spelling COLLATE NOCASE",
                (kind,),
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

    def get_name(self, name_id: int, voter_key: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM names WHERE id = ?", (name_id,)).fetchone()
            if not row:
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
        kind: str,
        spelling: str,
        created_by: str,
        locales: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if kind not in KINDS:
            raise ValueError("invalid kind")
        spelling = spelling.strip()
        if not spelling or len(spelling) > 80:
            raise ValueError("spelling required (1–80 chars)")
        created_by = (created_by or "").strip()[:80]
        locs = self._normalize_locales(locales)
        now = time.time()
        with self._lock:
            try:
                cur = self._conn.execute(
                    "INSERT INTO names (kind, spelling, created_by, created_at) VALUES (?, ?, ?, ?)",
                    (kind, spelling, created_by, now),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("name already exists for this kind") from exc
            name_id = int(cur.lastrowid)
            for lang, payload in locs.items():
                self._conn.execute(
                    "INSERT INTO locales (name_id, lang, pronunciation, origin, meaning) VALUES (?, ?, ?, ?, ?)",
                    (name_id, lang, payload["pronunciation"], payload["origin"], payload["meaning"]),
                )
            self._conn.commit()
        result = self.get_name(name_id)
        assert result is not None
        return result

    def update_locales(self, name_id: int, locales: dict[str, Any]) -> dict[str, Any] | None:
        locs = self._normalize_locales(locales)
        with self._lock:
            row = self._conn.execute("SELECT id FROM names WHERE id = ?", (name_id,)).fetchone()
            if not row:
                return None
            for lang, payload in locs.items():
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
        return self.get_name(name_id)

    def vote(
        self,
        name_id: int,
        voter_key: str,
        voter_name: str,
        value: int,
    ) -> dict[str, Any] | None:
        if value not in (-1, 0, 1):
            raise ValueError("vote must be -1, 0, or 1")
        voter_key = voter_key.strip()
        if not voter_key or len(voter_key) > 64:
            raise ValueError("invalid voter")
        voter_name = (voter_name or "").strip()[:80]
        with self._lock:
            row = self._conn.execute("SELECT id FROM names WHERE id = ?", (name_id,)).fetchone()
            if not row:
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
                    (name_id, voter_key, voter_name, value, time.time()),
                )
            self._conn.commit()
        return self.get_name(name_id, voter_key=voter_key)

    def delete_name(self, name_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM names WHERE id = ?", (name_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def export_snapshot(self) -> str:
        """Debug helper for tests."""
        with self._lock:
            names = [dict(r) for r in self._conn.execute("SELECT * FROM names").fetchall()]
            return json.dumps(names)
