"""In-process sliding-window rate limits (single-container deploy)."""

from __future__ import annotations

import threading
from collections import defaultdict, deque

from stork.effects import DEFAULT_CLOCK, DEFAULT_ENV, Clock, Env


def _env_int(name: str, default: int, *, env: Env = DEFAULT_ENV) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


def default_limits(*, env: Env = DEFAULT_ENV) -> dict[str, tuple[int, int]]:
    # action -> (max_hits, window_seconds)
    return {
        "create_board": (_env_int("STORK_RL_BOARDS_PER_HOUR", 5, env=env), 3600),
        "session": (_env_int("STORK_RL_SESSIONS_PER_HOUR", 60, env=env), 3600),
        "upload": (_env_int("STORK_RL_UPLOADS_PER_HOUR", 30, env=env), 3600),
        "idea": (_env_int("STORK_RL_IDEAS_PER_HOUR", 10, env=env), 3600),
        "generator": (_env_int("STORK_RL_GENERATOR_PER_HOUR", 60, env=env), 3600),
        "vote": (_env_int("STORK_RL_VOTES_PER_HOUR", 120, env=env), 3600),
    }


DEFAULTS: dict[str, tuple[int, int]] = default_limits()


class RateLimiter:
    def __init__(
        self,
        limits: dict[str, tuple[int, int]] | None = None,
        *,
        env: Env = DEFAULT_ENV,
        clock: Clock = DEFAULT_CLOCK,
    ) -> None:
        self._limits = dict(limits if limits is not None else default_limits(env=env))
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._now = clock.monotonic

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
