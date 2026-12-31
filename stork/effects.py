"""Explicit capability protocols and in-memory test fakes for Stork."""

from __future__ import annotations

import os
import smtplib
import ssl
import time
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol


class Env(Protocol):
    """Read-only view of environment variables."""

    def get(self, key: str, default: str = "") -> str: ...
    def __contains__(self, key: str) -> bool: ...


class Clock(Protocol):
    """Wall-clock and monotonic timestamp provider."""

    def now(self) -> float: ...
    def monotonic(self) -> float: ...


class SmtpTransport(Protocol):
    """Send an EmailMessage over SMTP."""

    def send(
        self,
        *,
        host: str,
        port: int,
        user: str,
        password: str,
        msg: EmailMessage,
    ) -> None: ...


class SystemEnv:
    def get(self, key: str, default: str = "") -> str:
        return os.environ.get(key, default)

    def __contains__(self, key: str) -> bool:
        return key in os.environ


class FakeEnv:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self._values: dict[str, str] = dict(values or {})

    def get(self, key: str, default: str = "") -> str:
        return self._values.get(key, default)

    def __contains__(self, key: str) -> bool:
        return key in self._values

    def set(self, key: str, value: str) -> None:
        self._values[key] = value

    def delete(self, key: str) -> None:
        self._values.pop(key, None)


class SystemClock:
    def now(self) -> float:
        return time.time()

    def monotonic(self) -> float:
        return time.monotonic()


class FakeClock:
    def __init__(self, now: float = 1_700_000_000.0, monotonic: float = 0.0) -> None:
        self._now = float(now)
        self._monotonic = float(monotonic)

    def now(self) -> float:
        return self._now

    def monotonic(self) -> float:
        return self._monotonic

    def advance(self, seconds: float) -> None:
        delta = float(seconds)
        self._now += delta
        self._monotonic += delta


class SystemSmtpTransport:
    def send(
        self,
        *,
        host: str,
        port: int,
        user: str,
        password: str,
        msg: EmailMessage,
    ) -> None:
        context = ssl.create_default_context()
        with smtplib.SMTP(host, port, timeout=20) as smtp:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            smtp.login(user, password)
            smtp.send_message(msg)


@dataclass(frozen=True)
class SentEmail:
    host: str
    port: int
    user: str
    password: str
    msg: EmailMessage


class FakeSmtpTransport:
    def __init__(self) -> None:
        self.sent: list[SentEmail] = []

    def send(
        self,
        *,
        host: str,
        port: int,
        user: str,
        password: str,
        msg: EmailMessage,
    ) -> None:
        self.sent.append(
            SentEmail(host=host, port=port, user=user, password=password, msg=msg)
        )


DEFAULT_ENV: Env = SystemEnv()
DEFAULT_CLOCK: Clock = SystemClock()
DEFAULT_SMTP: SmtpTransport = SystemSmtpTransport()
