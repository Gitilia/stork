"""World first-name corpus: load, filter, draw, remix (SQLite preferred, JSON fallback)."""

from __future__ import annotations

import json
import random
import re
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

VOWELS = set("aeiouyAEIOUYаеёиоуыэюяАЕЁИОУЫЭЮЯ")

_PKG = Path(__file__).resolve().parent
_ROOT = _PKG.parent
_SQLITE_CANDIDATES = [
    _PKG / "data" / "world-names.sqlite3",
    _ROOT / "data" / "world-names.sqlite3",
]
_JSON_CANDIDATES = [
    _PKG / "data" / "world-names.json",
    _ROOT / "data" / "world-names.json",
]


@dataclass(frozen=True)
class NameEntry:
    name: str
    regions: tuple[str, ...]
    gender: str


@dataclass
class SpinFilters:
    regions: list[str] | None = None
    length: int | None = None
    min_length: int | None = None
    max_length: int | None = None
    contains: str | None = None
    starts_with: str | None = None
    ends_with: str | None = None
    gender: str | None = None


def sqlite_path() -> Path | None:
    for path in _SQLITE_CANDIDATES:
        if path.is_file():
            return path
    return None


def regions_for_spelling(spelling: str) -> list[str]:
    """Return non-intl corpus regions for an exact casefold name match (empty if unknown)."""
    name = (spelling or "").strip()
    if not name:
        return []
    db = sqlite_path()
    if not db:
        return []
    try:
        con = _connect_ro(db)
        try:
            row = con.execute(
                "SELECT id FROM names WHERE name_cf = ? LIMIT 1",
                (name.casefold(),),
            ).fetchone()
            if not row:
                return []
            return [
                str(r["region"])
                for r in con.execute(
                    "SELECT region FROM name_regions WHERE name_id = ? ORDER BY region",
                    (row["id"],),
                ).fetchall()
                if r["region"] != "intl"
            ]
        finally:
            con.close()
    except Exception:  # noqa: BLE001 — corpus optional at runtime
        return []


def corpus_path() -> Path | None:
    """JSON corpus path (fallback). Prefer sqlite_path() when present."""
    for path in _JSON_CANDIDATES:
        if path.is_file():
            return path
    return None


def _connect_ro(path: Path) -> sqlite3.Connection:
    uri = f"file:{path}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    return con


@lru_cache(maxsize=1)
def load_corpus() -> tuple[NameEntry, ...]:
    """Load full corpus into memory (JSON path, or small DBs). Prefer SQL filters for large SQLite."""
    path = corpus_path()
    if not path:
        # Materialize from sqlite only if needed by legacy callers / tests without filters
        db = sqlite_path()
        if not db:
            return ()
        return tuple(_sqlite_fetch_pool(SpinFilters(), limit=50_000, randomize=False))
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("names") if isinstance(raw, dict) else raw
    out: list[NameEntry] = []
    for row in items or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        regions = tuple(sorted({str(r).strip().lower() for r in (row.get("regions") or []) if str(r).strip()}))
        gender = str(row.get("gender") or "u").strip().lower()[:1] or "u"
        if gender not in {"f", "m", "u"}:
            gender = "u"
        out.append(NameEntry(name=name, regions=regions, gender=gender))
    return tuple(out)


def _letters_only_len(name: str) -> int:
    return sum(1 for c in name if c.isalpha())


def _sql_where(filters: SpinFilters) -> tuple[str, list[Any]]:
    clauses: list[str] = ["1=1"]
    params: list[Any] = []
    if filters.regions:
        wanted = sorted({r.strip().lower() for r in filters.regions if r.strip()})
        if wanted:
            placeholders = ",".join("?" for _ in wanted)
            clauses.append(
                f"EXISTS (SELECT 1 FROM name_regions nr "
                f"WHERE nr.name_id = names.id AND nr.region IN ({placeholders}))"
            )
            params.extend(wanted)
    if filters.gender in {"f", "m"}:
        clauses.append("names.gender IN (?, 'u')")
        params.append(filters.gender)
    if filters.length is not None:
        clauses.append("names.len_alpha = ?")
        params.append(int(filters.length))
    if filters.min_length is not None:
        clauses.append("names.len_alpha >= ?")
        params.append(int(filters.min_length))
    if filters.max_length is not None:
        clauses.append("names.len_alpha <= ?")
        params.append(int(filters.max_length))
    if filters.contains:
        needles = [p.strip().casefold() for p in re.split(r"[\s,]+", filters.contains) if p.strip()]
        for needle in needles:
            clauses.append("instr(names.name_cf, ?) > 0")
            params.append(needle)
    if filters.starts_with:
        prefix = filters.starts_with.strip().casefold()
        if prefix:
            clauses.append("names.name_cf LIKE ?")
            params.append(f"{prefix}%")
    if filters.ends_with:
        suffix = filters.ends_with.strip().casefold()
        if suffix:
            clauses.append("names.name_cf LIKE ?")
            params.append(f"%{suffix}")
    return " AND ".join(clauses), params


def _entry_from_row(con: sqlite3.Connection, row: sqlite3.Row) -> NameEntry:
    regions = [
        str(r[0])
        for r in con.execute(
            "SELECT region FROM name_regions WHERE name_id = ? ORDER BY region",
            (row["id"],),
        )
    ]
    return NameEntry(name=str(row["name"]), regions=tuple(regions), gender=str(row["gender"]))


def _sqlite_count(filters: SpinFilters) -> int:
    db = sqlite_path()
    if not db:
        return 0
    where, params = _sql_where(filters)
    with _connect_ro(db) as con:
        return int(con.execute(f"SELECT COUNT(*) FROM names WHERE {where}", params).fetchone()[0])


def _sqlite_fetch_pool(filters: SpinFilters, *, limit: int, randomize: bool) -> list[NameEntry]:
    db = sqlite_path()
    if not db:
        return []
    where, params = _sql_where(filters)
    order = "ORDER BY RANDOM()" if randomize else "ORDER BY names.id"
    sql = f"SELECT id, name, gender FROM names WHERE {where} {order} LIMIT ?"
    with _connect_ro(db) as con:
        rows = con.execute(sql, [*params, int(limit)]).fetchall()
        return [_entry_from_row(con, row) for row in rows]


def _sqlite_sample_pool(filters: SpinFilters, *, limit: int) -> list[NameEntry]:
    return _sqlite_fetch_pool(filters, limit=limit, randomize=True)


def _sqlite_pick_one(filters: SpinFilters, rng: random.Random) -> NameEntry | None:
    db = sqlite_path()
    if not db:
        return None
    where, params = _sql_where(filters)
    with _connect_ro(db) as con:
        total = int(con.execute(f"SELECT COUNT(*) FROM names WHERE {where}", params).fetchone()[0])
        if total <= 0:
            return None
        offset = rng.randrange(total)
        row = con.execute(
            f"SELECT id, name, gender FROM names WHERE {where} LIMIT 1 OFFSET ?",
            [*params, offset],
        ).fetchone()
        if not row:
            return None
        return _entry_from_row(con, row)


def _sqlite_meta() -> dict[str, Any] | None:
    db = sqlite_path()
    if not db:
        return None
    with _connect_ro(db) as con:
        total_row = con.execute("SELECT value FROM meta WHERE key = 'total'").fetchone()
        regions_row = con.execute("SELECT value FROM meta WHERE key = 'regions_json'").fetchone()
        if total_row and regions_row:
            counts = json.loads(str(regions_row[0]))
            return {
                "total": int(total_row[0]),
                "regions": [{"id": k, "count": int(v)} for k, v in sorted(counts.items())],
                "modes": ["draw", "remix"],
                "filters": [
                    "regions",
                    "length",
                    "min_length",
                    "max_length",
                    "contains",
                    "starts_with",
                    "ends_with",
                    "gender",
                ],
                "backend": "sqlite",
            }
        # Rebuild meta if missing
        total = int(con.execute("SELECT COUNT(*) FROM names").fetchone()[0])
        counts: dict[str, int] = {}
        for region, count in con.execute(
            "SELECT region, COUNT(*) FROM name_regions GROUP BY region ORDER BY region"
        ):
            counts[str(region)] = int(count)
        return {
            "total": total,
            "regions": [{"id": k, "count": counts[k]} for k in sorted(counts)],
            "modes": ["draw", "remix"],
            "filters": [
                "regions",
                "length",
                "min_length",
                "max_length",
                "contains",
                "starts_with",
                "ends_with",
                "gender",
            ],
            "backend": "sqlite",
        }


def meta() -> dict[str, Any]:
    sqlite_meta = _sqlite_meta()
    if sqlite_meta is not None:
        return sqlite_meta
    names = load_corpus()
    counts: dict[str, int] = {}
    for entry in names:
        for region in entry.regions:
            counts[region] = counts.get(region, 0) + 1
    return {
        "total": len(names),
        "regions": [{"id": k, "count": counts[k]} for k in sorted(counts)],
        "modes": ["draw", "remix"],
        "filters": [
            "regions",
            "length",
            "min_length",
            "max_length",
            "contains",
            "starts_with",
            "ends_with",
            "gender",
        ],
        "backend": "json",
    }


def filter_pool(filters: SpinFilters, *, limit: int | None = None) -> list[NameEntry]:
    if sqlite_path():
        count = _sqlite_count(filters)
        if count <= 0:
            return []
        # Prefer the full match set when it fits; otherwise a random sample.
        cap = limit if limit is not None else min(count, 50_000)
        if count <= cap:
            return _sqlite_fetch_pool(filters, limit=count, randomize=False)
        return _sqlite_fetch_pool(filters, limit=cap, randomize=True)

    pool = list(load_corpus())
    if filters.regions:
        wanted = {r.strip().lower() for r in filters.regions if r.strip()}
        if wanted:
            pool = [n for n in pool if wanted.intersection(n.regions)]
    if filters.gender in {"f", "m"}:
        pool = [n for n in pool if n.gender in {filters.gender, "u"}]
    if filters.length is not None:
        pool = [n for n in pool if _letters_only_len(n.name) == filters.length]
    if filters.min_length is not None:
        pool = [n for n in pool if _letters_only_len(n.name) >= filters.min_length]
    if filters.max_length is not None:
        pool = [n for n in pool if _letters_only_len(n.name) <= filters.max_length]
    if filters.contains:
        needles = [p.strip().casefold() for p in re.split(r"[\s,]+", filters.contains) if p.strip()]
        for needle in needles:
            pool = [n for n in pool if needle in n.name.casefold()]
    if filters.starts_with:
        prefix = filters.starts_with.strip().casefold()
        if prefix:
            pool = [n for n in pool if n.name.casefold().startswith(prefix)]
    if filters.ends_with:
        suffix = filters.ends_with.strip().casefold()
        if suffix:
            pool = [n for n in pool if n.name.casefold().endswith(suffix)]
    return pool


def _syllables(name: str) -> list[str]:
    """Rough split on vowel→consonant boundaries for remixing."""
    clean = "".join(c for c in name if c.isalpha())
    if len(clean) <= 2:
        return [clean] if clean else []
    parts: list[str] = []
    buf = clean[0]
    for i in range(1, len(clean)):
        prev, ch = clean[i - 1], clean[i]
        if prev in VOWELS and ch not in VOWELS and len(buf) >= 2:
            parts.append(buf)
            buf = ch
        else:
            buf += ch
    if buf:
        parts.append(buf)
    return parts or [clean]


def _script_bucket(name: str) -> str:
    for ch in name:
        if not ch.isalpha():
            continue
        o = ord(ch)
        if 0x0590 <= o <= 0x05FF:
            return "he"
        if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F:
            return "ar"
        if 0x0400 <= o <= 0x04FF:
            return "cyr"
        if o < 128:
            return "lat"
        return "other"
    return "other"


_REGION_SCRIPT = {
    "en": "lat",
    "fr": "lat",
    "de": "lat",
    "es": "lat",
    "it": "lat",
    "pt": "lat",
    "nl": "lat",
    "sv": "lat",
    "no": "lat",
    "da": "lat",
    "fi": "lat",
    "pl": "lat",
    "tr": "lat",
    "intl": "lat",
    "ru": "cyr",
    "he": "he",
    "ar": "ar",
    "hi": "other",
    "zh": "other",
    "ja": "other",
    "ko": "other",
}


def remix_name(
    pool: list[NameEntry],
    rng: random.Random | None = None,
    *,
    preferred_scripts: list[str] | None = None,
    filters: SpinFilters | None = None,
    max_attempts: int = 80,
) -> str:
    rng = rng or random.Random()
    if len(pool) < 2:
        raise ValueError("need at least 2 matching names to remix — loosen filters")
    # Keep remix within one writing system so we don't glue Latin + Arabic, etc.
    by_script: dict[str, list[NameEntry]] = {}
    for entry in pool:
        by_script.setdefault(_script_bucket(entry.name), []).append(entry)
    usable = {script: entries for script, entries in by_script.items() if len(entries) >= 2}
    if not usable:
        raise ValueError("need at least 2 matching names to remix — loosen filters")
    chosen: list[NameEntry] | None = None
    for script in preferred_scripts or []:
        if script in usable:
            chosen = usable[script]
            break
    if chosen is None:
        ranked = sorted(usable.items(), key=lambda pair: (0 if pair[0] == "lat" else 1, -len(pair[1]), pair[0]))
        chosen = ranked[0][1]
    script_pool = chosen
    pool_cf = {n.name.casefold() for n in script_pool}
    target_len = int(filters.length) if filters and filters.length is not None else None

    for _ in range(max_attempts):
        if target_len is not None:
            spelling = _remix_fixed_length(script_pool, target_len, rng)
        else:
            spelling = _remix_syllables(script_pool, rng, pool_cf=pool_cf)
        if not spelling:
            continue
        if filters is None or _passes_result_filters(spelling, filters):
            return spelling
    raise ValueError("could not remix within filters — try Draw or loosen length / letters")


def _alpha_only(name: str) -> str:
    return "".join(c for c in name if c.isalpha())


def _remix_fixed_length(pool: list[NameEntry], length: int, rng: random.Random) -> str:
    """Splice two names so the result has exactly `length` letters."""
    if length < 2:
        return ""
    usable = [n for n in pool if len(_alpha_only(n.name)) >= 2]
    if len(usable) < 2:
        usable = list(pool)
    if len(usable) < 2:
        return ""
    a, b = rng.sample(usable, 2)
    left = _alpha_only(a.name)
    right = _alpha_only(b.name)
    # Prefer a split that both sides can satisfy; fall back to padding from either side.
    candidates = [s for s in range(1, length) if len(left) >= s and len(right) >= (length - s)]
    if candidates:
        split = rng.choice(candidates)
        spelling = left[:split] + right[-(length - split) :]
    else:
        # Cycle letters if a name is short.
        blob = (left + right) * 3
        if len(blob) < length:
            return ""
        start = rng.randrange(0, max(1, len(blob) - length + 1))
        spelling = blob[start : start + length]
    if _script_bucket(spelling) == "lat":
        spelling = spelling[:1].upper() + spelling[1:].lower()
    return spelling[:40]


def _remix_syllables(
    pool: list[NameEntry],
    rng: random.Random,
    *,
    pool_cf: set[str],
) -> str:
    picks = rng.sample(pool, k=min(3, len(pool)))
    chunks: list[str] = []
    for entry in picks:
        parts = _syllables(entry.name)
        if parts:
            chunks.append(rng.choice(parts))
    if len(chunks) < 2:
        chunks = [
            picks[0].name[: max(2, len(picks[0].name) // 2)],
            picks[1].name[len(picks[1].name) // 2 :],
        ]
    spelling = "".join(chunks)
    if _script_bucket(spelling) == "lat":
        spelling = spelling[:1].upper() + spelling[1:].lower() if spelling else ""
    if not spelling or not any(c.isalpha() for c in spelling):
        return ""
    if spelling.casefold() in pool_cf and _script_bucket(spelling) == "lat":
        spelling = spelling + rng.choice(["a", "i", "o", "y", "el", "ra"])
        spelling = spelling[:1].upper() + spelling[1:].lower()
    return spelling[:40]

def _preferred_scripts(filters: SpinFilters) -> list[str]:
    prefs: list[str] = []
    for region in filters.regions or []:
        script = _REGION_SCRIPT.get(region.strip().lower())
        if script and script not in prefs:
            prefs.append(script)
    if not prefs:
        prefs.append("lat")
    return prefs


def _passes_result_filters(spelling: str, filters: SpinFilters) -> bool:
    """Apply length / letter filters to a generated spelling (especially remix)."""
    n = _letters_only_len(spelling)
    if filters.length is not None and n != int(filters.length):
        return False
    if filters.min_length is not None and n < int(filters.min_length):
        return False
    if filters.max_length is not None and n > int(filters.max_length):
        return False
    if filters.contains:
        needles = [p.strip().casefold() for p in re.split(r"[\s,]+", filters.contains) if p.strip()]
        for needle in needles:
            if needle not in spelling.casefold():
                return False
    if filters.starts_with:
        prefix = filters.starts_with.strip().casefold()
        if prefix and not spelling.casefold().startswith(prefix):
            return False
    if filters.ends_with:
        suffix = filters.ends_with.strip().casefold()
        if suffix and not spelling.casefold().endswith(suffix):
            return False
    return True


def spin(
    mode: str,
    filters: SpinFilters,
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    mode = (mode or "draw").strip().lower()
    if mode not in {"draw", "remix"}:
        raise ValueError("mode must be draw or remix")
    rng = rng or random.Random()
    preferred = _preferred_scripts(filters)

    if sqlite_path():
        pool_size = _sqlite_count(filters)
        if pool_size <= 0:
            raise ValueError("no matches — loosen filters")
        if mode == "draw":
            pick = _sqlite_pick_one(filters, rng)
            if not pick:
                raise ValueError("no matches — loosen filters")
            return {
                "spelling": pick.name,
                "mode": mode,
                "source_hint": f"draw · {', '.join(pick.regions) or 'intl'}",
                "pool_size": pool_size,
                "gender": pick.gender,
                "regions": list(pick.regions),
            }
        if pool_size < 2:
            raise ValueError("need at least 2 matching names to remix — loosen filters")
        pool = _sqlite_sample_pool(filters, limit=min(500, pool_size))
        spelling = remix_name(pool, rng=rng, preferred_scripts=preferred, filters=filters)
        return {
            "spelling": spelling,
            "mode": mode,
            "source_hint": f"remix · from {pool_size} matches",
            "pool_size": pool_size,
            "gender": "u",
            "regions": sorted({r for n in pool for r in n.regions})[:8],
        }

    pool = filter_pool(filters)
    if not pool:
        raise ValueError("no matches — loosen filters")
    if mode == "draw":
        pick = rng.choice(pool)
        return {
            "spelling": pick.name,
            "mode": mode,
            "source_hint": f"draw · {', '.join(pick.regions) or 'intl'}",
            "pool_size": len(pool),
            "gender": pick.gender,
            "regions": list(pick.regions),
        }
    spelling = remix_name(pool, rng=rng, preferred_scripts=preferred, filters=filters)
    return {
        "spelling": spelling,
        "mode": mode,
        "source_hint": f"remix · from {len(pool)} matches",
        "pool_size": len(pool),
        "gender": "u",
        "regions": sorted({r for n in pool for r in n.regions})[:8],
    }
