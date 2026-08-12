"""In-process sliding-window rate limits (single-container deploy)."""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


# action -> (max_hits, window_seconds)
DEFAULTS: dict[str, tuple[int, int]] = {
    "create_board": (_env_int("STORK_RL_BOARDS_PER_HOUR", 5), 3600),
    "session": (_env_int("STORK_RL_SESSIONS_PER_HOUR", 60), 3600),
    "upload": (_env_int("STORK_RL_UPLOADS_PER_HOUR", 30), 3600),
    "idea": (_env_int("STORK_RL_IDEAS_PER_HOUR", 10), 3600),
    "generator": (_env_int("STORK_RL_GENERATOR_PER_HOUR", 60), 3600),
    "vote": (_env_int("STORK_RL_VOTES_PER_HOUR", 120), 3600),
}


class RateLimiter:
    def __init__(self, limits: dict[str, tuple[int, int]] | None = None) -> None:
        self._limits = dict(limits or DEFAULTS)
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._now = time.monotonic

    def set_clock(self, fn) -> None:
        self._now = fn

    def configure(self, action: str, max_hits: int, window_seconds: int) -> None:
        self._limits[action] = (max(1, max_hits), max(1, window_seconds))

    def check(self, action: str, key: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        max_hits, window = self._limits.get(action, (1000, 3600))
        now = self._now()
        bucket_key = (action, key)
        with self._lock:
            q = self._hits[bucket_key]
            cutoff = now - window
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= max_hits:
                retry = max(1, int(window - (now - q[0])) + 1)
                return False, retry
            q.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()
